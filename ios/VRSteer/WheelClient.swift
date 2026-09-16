import Foundation
import Network

/// Finds the PC receiver over Bonjour and streams control packets to it by UDP.
final class WheelClient: ObservableObject {

    enum Status: Equatable {
        case searching
        case connected(String)
        case disconnected

        var label: String {
            switch self {
            case .searching:            return "Searching..."
            case .connected(let name):  return "Connected to \(name)"
            case .disconnected:         return "Disconnected"
            }
        }
    }

    @Published private(set) var status: Status = .searching

    private var browser: NWBrowser?
    private var connection: NWConnection?
    private var currentEndpoint: NWEndpoint?
    private let queue = DispatchQueue(label: "wheelbridge.network")
    private let encoder = JSONEncoder()

    private struct Packet: Encodable {
        let steering: Double
        /// 0.0 (released) ... 1.0 (floored). These were booleans in Phase 1;
        /// the receiver reads them as floats now and drives the vJoy Y and Z
        /// axes with them.
        let accel: Double
        let brake: Double
        /// Climbs by one per packet so the receiver can drop anything that
        /// arrives late or out of order.
        let seq: Int
    }

    private var seq = 0

    // MARK: - Discovery

    func start() {
        let parameters = NWParameters()
        parameters.includePeerToPeer = true

        let browser = NWBrowser(
            for: .bonjour(type: "_wheelbridge._udp", domain: nil),
            using: parameters
        )

        browser.browseResultsChangedHandler = { [weak self] results, _ in
            guard let self else { return }
            guard let result = results.first else {
                self.tearDownConnection()
                self.publish(.searching)
                return
            }
            self.connect(to: result)
        }

        browser.start(queue: queue)
        self.browser = browser
        publish(.searching)
    }

    func stop() {
        browser?.cancel()
        browser = nil
        tearDownConnection()
        publish(.disconnected)
    }

    private func connect(to result: NWBrowser.Result) {
        // Already talking to this exact service -- nothing to do.
        guard result.endpoint != currentEndpoint else { return }

        tearDownConnection()
        currentEndpoint = result.endpoint

        var name = "PC"
        if case let .service(serviceName, _, _, _) = result.endpoint {
            name = serviceName
        }

        let connection = NWConnection(to: result.endpoint, using: .udp)
        connection.stateUpdateHandler = { [weak self] state in
            guard let self else { return }
            switch state {
            case .ready:
                self.publish(.connected(name))
            case .failed, .cancelled:
                self.publish(.disconnected)
            default:
                break
            }
        }
        connection.start(queue: queue)
        self.connection = connection
    }

    private func tearDownConnection() {
        connection?.cancel()
        connection = nil
        currentEndpoint = nil
    }

    // MARK: - Sending

    /// Called at ~60 Hz. Silently drops the packet if we aren't connected yet.
    func send(steering: Double, accel: Double, brake: Double) {
        guard let connection, connection.state == .ready else { return }
        seq += 1
        let packet = Packet(
            steering: steering,
            accel: min(max(accel, 0), 1),
            brake: min(max(brake, 0), 1),
            seq: seq
        )
        guard let data = try? encoder.encode(packet) else { return }

        connection.send(content: data, completion: .idempotent)
    }

    private func publish(_ status: Status) {
        DispatchQueue.main.async { self.status = status }
    }
}
