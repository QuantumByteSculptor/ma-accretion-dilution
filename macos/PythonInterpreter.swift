import Darwin
import Foundation

struct PythonInterpreter {
    let project: URL
    let configuredPath: String?

    func find(environment: [String: String] = ProcessInfo.processInfo.environment) -> URL? {
        let preferredPaths = [environment["MA_DASHBOARD_PYTHON"], configuredPath].compactMap { $0 }
        let virtualEnvironment = project.appendingPathComponent(".venv/bin/python3").path
        let shellPaths = (environment["PATH"] ?? "").split(separator: ":").map { "\($0)/python3" }
        let paths = preferredPaths + [virtualEnvironment] + shellPaths + [
            "/opt/homebrew/bin/python3", "/usr/local/bin/python3",
            FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".local/bin/python3").path,
        ]
        if let python = paths.lazy.filter({ $0 != "/usr/bin/python3" })
            .map({ URL(fileURLWithPath: $0) }).first(where: isUsable) {
            return python
        }
        let applePython = URL(fileURLWithPath: "/usr/bin/python3")
        guard succeeds("/usr/bin/xcode-select", arguments: ["-p"]),
              isUsable(applePython) else { return nil }
        return applePython
    }

    private func isUsable(_ url: URL) -> Bool {
        succeeds(url.path, arguments: ["-c", "import sys; sys.exit(sys.version_info < (3, 9))"])
    }

    private func succeeds(_ executable: String, arguments: [String]) -> Bool {
        guard FileManager.default.isExecutableFile(atPath: executable) else { return false }
        let process = Process()
        process.executableURL = URL(fileURLWithPath: executable)
        process.arguments = arguments
        process.currentDirectoryURL = project
        process.standardInput = FileHandle.nullDevice
        process.standardOutput = FileHandle.nullDevice
        process.standardError = FileHandle.nullDevice
        do {
            return try runProcess(process, timeout: 1.5)
        } catch {
            return false
        }
    }
}


/// Starts a child process with a finite execution time and reaps it on timeout.
func runProcess(_ process: Process, timeout: TimeInterval) throws -> Bool {
    let exited = DispatchSemaphore(value: 0)
    process.terminationHandler = { _ in exited.signal() }
    try process.run()
    if exited.wait(timeout: .now() + timeout) == .timedOut {
        if process.isRunning { kill(process.processIdentifier, SIGKILL) }
        process.waitUntilExit()
        return false
    }
    return process.terminationStatus == 0
}
