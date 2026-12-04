import AppKit
import UniformTypeIdentifiers
import WebKit

@main
@MainActor
final class Launcher: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKScriptMessageHandlerWithReply {
    private var window: NSWindow?
    private var webView: WKWebView?
    private var python: URL?
    private var script: URL?
    private var requestsInFlight = 0

    static func main() {
        let app = NSApplication.shared
        let launcher = Launcher()
        app.delegate = launcher
        app.setActivationPolicy(.regular)
        launcher.installMenu(app)
        withExtendedLifetime(launcher) {
            app.run()
        }
    }

    private func installMenu(_ app: NSApplication) {
        let menu = NSMenu()
        let appItem = NSMenuItem()
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "Quitter Simulateur M&A",
                        action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appItem.submenu = appMenu
        menu.addItem(appItem)

        let editItem = NSMenuItem()
        let editMenu = NSMenu(title: "Édition")
        for (title, action, key) in [
            ("Annuler", "undo:", "z"), ("Couper", "cut:", "x"),
            ("Copier", "copy:", "c"), ("Coller", "paste:", "v"),
            ("Tout sélectionner", "selectAll:", "a"),
        ] {
            editMenu.addItem(withTitle: title, action: NSSelectorFromString(action), keyEquivalent: key)
        }
        editItem.submenu = editMenu
        menu.addItem(editItem)

        let viewItem = NSMenuItem()
        let viewMenu = NSMenu(title: "Présentation")
        let reload = viewMenu.addItem(withTitle: "Recharger le tableau de bord",
                                      action: #selector(reloadDashboard), keyEquivalent: "r")
        reload.target = self
        viewItem.submenu = viewMenu
        menu.addItem(viewItem)
        app.mainMenu = menu
    }

    @objc private func reloadDashboard() { webView?.reload() }

    func applicationDidFinishLaunching(_ notification: Notification) {
        guard let resources = Bundle.main.resourceURL else {
            showError("Les fichiers du tableau de bord sont introuvables.")
            return
        }
        let script = resources.appendingPathComponent("dashboard.py")
        let assets = resources.appendingPathComponent("dashboard", isDirectory: true)
        let index = assets.appendingPathComponent("index.html")
        guard [script, index].allSatisfy({ FileManager.default.isReadableFile(atPath: $0.path) }) else {
            showError("Les fichiers du tableau de bord sont introuvables.")
            return
        }

        let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1160, height: 900),
                              styleMask: [.titled, .closable, .miniaturizable, .resizable],
                              backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        window.title = "Simulateur M&A"
        window.appearance = NSAppearance(named: .darkAqua)
        window.minSize = NSSize(width: 380, height: 420)
        let loading = NSTextField(labelWithString: "Recherche de Python…")
        loading.alignment = .center
        window.contentView = loading
        window.center()
        self.window = window
        window.makeKeyAndOrderFront(nil)
        NSApplication.shared.activate(ignoringOtherApps: true)

        let project = Bundle.main.bundleURL.deletingLastPathComponent()
        let configured = Bundle.main.object(forInfoDictionaryKey: "DashboardPython") as? String
        let interpreter = PythonInterpreter(project: project, configuredPath: configured)
        Task {
            let selected = await Task.detached(priority: .userInitiated) { interpreter.find() }.value
            guard let selected else {
                showError("Aucun interpréteur utilisable n’a répondu. Vérifiez Python 3.9 ou plus récent, puis rouvrez l’application.")
                return
            }
            python = selected
            self.script = script

            let configuration = WKWebViewConfiguration()
            configuration.userContentController.addScriptMessageHandler(self, contentWorld: .page, name: "dashboard")
            let view = WKWebView(frame: .zero, configuration: configuration)
            view.navigationDelegate = self
            view.underPageBackgroundColor = NSColor(calibratedWhite: 9.0 / 255, alpha: 1)
            webView = view
            window.contentView = view
            view.loadFileURL(index, allowingReadAccessTo: assets)
        }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping @MainActor @Sendable (WKNavigationActionPolicy) -> Void) {
        let url = action.request.url
        if let url, url.scheme == "https", action.navigationType == .linkActivated {
            NSWorkspace.shared.open(url)
        }
        decisionHandler(url?.isFileURL == true ? .allow : .cancel)
    }

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage,
                               replyHandler: @escaping @MainActor @Sendable (Any?, String?) -> Void) {
        guard message.frameInfo.isMainFrame, let python, let script,
              let request = message.body as? [String: Any], let path = request["path"] as? String,
              let data = try? JSONSerialization.data(withJSONObject: request), data.count <= 8192 else {
            replyHandler(nil, "Requête du tableau de bord invalide.")
            return
        }
        guard requestsInFlight < 2 else {
            replyHandler(nil, "Un calcul est en cours. Réessayez.")
            return
        }

        requestsInFlight += 1
        Task {
            let response = await Task.detached(priority: .userInitiated) {
                try? Self.calculate(using: python, script: script, data: data)
            }.value
            requestsInFlight -= 1
            guard let response,
                  let payload = (try? JSONSerialization.jsonObject(with: response)) as? [String: Any] else {
                replyHandler(nil, "Le calcul Python a échoué ou dépassé le délai.")
                return
            }
            if path == "/api/export", let csv = payload["result"] as? String {
                saveCSV(csv, replyHandler: replyHandler)
            } else {
                replyHandler(payload, nil)
            }
        }
    }

    nonisolated private static func calculate(using python: URL, script: URL, data: Data) throws -> Data? {
        let manager = FileManager.default
        let directory = manager.temporaryDirectory.appendingPathComponent("ma-\(UUID().uuidString)", isDirectory: true)
        try manager.createDirectory(at: directory, withIntermediateDirectories: false,
                                    attributes: [.posixPermissions: 0o700])
        defer { try? manager.removeItem(at: directory) }

        let inputURL = directory.appendingPathComponent("input.json")
        let outputURL = directory.appendingPathComponent("output.json")
        try data.write(to: inputURL)
        try Data().write(to: outputURL)
        let input = try FileHandle(forReadingFrom: inputURL)
        let output = try FileHandle(forWritingTo: outputURL)
        defer {
            try? input.close()
            try? output.close()
        }

        let process = Process()
        process.executableURL = python
        process.arguments = ["-B", script.path, "--native-request"]
        process.currentDirectoryURL = script.deletingLastPathComponent()
        process.standardInput = input
        process.standardOutput = output
        process.standardError = FileHandle.nullDevice
        guard try runProcess(process, timeout: 5) else { return nil }
        return try Data(contentsOf: outputURL)
    }

    private func saveCSV(_ csv: String, replyHandler: @escaping @MainActor @Sendable (Any?, String?) -> Void) {
        guard let window else {
            replyHandler(nil, "La fenêtre d’export n’est plus disponible.")
            return
        }
        let panel = NSSavePanel()
        panel.allowedContentTypes = [.commaSeparatedText]
        panel.nameFieldStringValue = "simulation-ma.csv"
        panel.beginSheetModal(for: window) { response in
            guard response == .OK, let url = panel.url else {
                replyHandler(["result": false], nil)
                return
            }
            do {
                try csv.write(to: url, atomically: true, encoding: .utf8)
                replyHandler(["result": true], nil)
            } catch {
                replyHandler(nil, "Impossible d’enregistrer le CSV.")
            }
        }
    }

    private func showError(_ message: String) {
        NSApplication.shared.activate(ignoringOtherApps: true)
        let alert = NSAlert()
        alert.messageText = "Impossible d’ouvrir Simulateur M&A"
        alert.informativeText = message
        alert.runModal()
        NSApplication.shared.terminate(nil)
    }
}
