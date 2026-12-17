// Native macOS menu extra. The private backend stays bound to 127.0.0.1.
// Headless tests execute the same service supervisor without creating NSApplication.
import AppKit
import Darwin
import Foundation

struct LaunchError: LocalizedError {
    let message: String
    init(_ message: String) { self.message = message }
    var errorDescription: String? { message }
}

struct Options: Sendable {
    let port: Int
    let data: URL
    let web: URL
    let executable: URL
    let headless: Bool

    var log: URL { data.appendingPathComponent("service.log") }
    var enableAI: URL { data.appendingPathComponent("LocalAI.on") }

    init() throws {
        let env = ProcessInfo.processInfo.environment
        headless = env["NEXUS_MAC_HEADLESS"] == "1"
        if headless {
            guard let configured = Int(env["NEXUS_PORT"] ?? ""),
                  (1024...65535).contains(configured), configured != 8731, configured != 18732, configured != 18735, configured != 18738,
                  let dir = env["NEXUS_DATA_DIR"], dir.hasPrefix("/") else {
                throw LaunchError("静默测试需使用独立的绝对数据路径和临时端口。")
            }
            port = configured
            data = URL(fileURLWithPath: dir, isDirectory: true).standardizedFileURL
        } else {
            port = 18738
            let support = try FileManager.default.url(for: .applicationSupportDirectory,
                                                      in: .userDomainMask, appropriateFor: nil, create: false)
            data = support.appendingPathComponent("NexusFiles13/Demo", isDirectory: true)
        }
        guard let resources = Bundle.main.resourceURL else {
            throw LaunchError("应用资源不完整，请重新解压整个应用。")
        }
        executable = resources.appendingPathComponent("Service/NexusService")
        web = resources.appendingPathComponent("web", isDirectory: true)
    }
}

private final class LocalOnly: NSObject, URLSessionTaskDelegate, @unchecked Sendable {
    // A port already occupied by another product must not redirect this probe outside the machine.
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest,
                    completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}

private enum Probe {
    case missing, occupied, ready
}
private final class ProbeResult: @unchecked Sendable {
    var state = Probe.missing
}

final class ServiceSupervisor: @unchecked Sendable {
    let options: Options
    private let lock = NSLock()
    private var process: Process?
    private var input: Pipe?
    private var activePort: Int
    var port: Int {
        lock.lock()
        defer { lock.unlock() }
        return activePort
    }
    var address: URL { URL(string: "http://127.0.0.1:\(port)/")! }
    private var stopping = false
    private let http: URLSession

    init(_ options: Options) {
        self.options = options
        self.activePort = options.port
        let config = URLSessionConfiguration.ephemeral
        config.connectionProxyDictionary = ["HTTPEnable": 0, "HTTPSEnable": 0, "SOCKSEnable": 0]
        config.urlCache = nil
        config.httpCookieStorage = nil
        config.httpShouldSetCookies = false
        config.timeoutIntervalForRequest = 0.75
        config.timeoutIntervalForResource = 1.5
        http = URLSession(configuration: config, delegate: LocalOnly(), delegateQueue: nil)
    }

    private func probe() -> Probe {
        let finished = DispatchSemaphore(value: 0)
        let result = ProbeResult()
        var request = URLRequest(url: URL(string: "api/health?menu=1", relativeTo: address)!.absoluteURL)
        request.cachePolicy = .reloadIgnoringLocalAndRemoteCacheData
        let task = http.dataTask(with: request) { data, response, error in
            defer { finished.signal() }
            guard let response = response as? HTTPURLResponse else {
                if let error = error as? URLError, error.code != .cannotConnectToHost {
                    result.state = .occupied
                }
                return
            }
            result.state = .occupied
            guard response.statusCode == 200, let data, data.count < 8192,
                  let fields = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                  fields["app"] as? String == "nexus", fields["ok"] as? Bool == true,
                  fields["demo"] as? Bool == true,
                  fields["mail_mode"] as? String == "local", fields["ui_ready"] as? Bool == true,
                  fields["version"] as? String == "1.3.1" else { return }
            result.state = .ready
        }
        task.resume()
        if finished.wait(timeout: .now() + 2) == .timedOut {
            task.cancel()
            return .occupied
        }
        return result.state
    }

    private func logHandle() throws -> FileHandle {
        let fs = FileManager.default
        try fs.createDirectory(at: options.data, withIntermediateDirectories: true,
                               attributes: [.posixPermissions: 0o700])
        if let size = try? fs.attributesOfItem(atPath: options.log.path)[.size] as? NSNumber,
           size.intValue > 2_097_152 {
            let prior = options.data.appendingPathComponent("service.previous.log")
            try? fs.removeItem(at: prior)
            try fs.moveItem(at: options.log, to: prior)
        }
        if !fs.fileExists(atPath: options.log.path) {
            fs.createFile(atPath: options.log.path, contents: nil, attributes: [.posixPermissions: 0o600])
        }
        let output = try FileHandle(forWritingTo: options.log)
        try output.seekToEnd()
        return output
    }

    private func spawn() throws -> Pipe {
        lock.lock()
        defer { lock.unlock() }
        guard !stopping else { throw LaunchError("应用正在关闭。") }
        if let existing = process, existing.isRunning { throw LaunchError("本地服务已在运行。") }
        let fs = FileManager.default
        guard fs.isExecutableFile(atPath: options.executable.path),
              fs.fileExists(atPath: options.web.appendingPathComponent("index.html").path) else {
            throw LaunchError("应用文件不完整，请重新打开完整的“脉络 Nexus 1.3.app”。")
        }
        let child = Process()
        child.executableURL = options.executable
        child.arguments = ["--menu-service"]
        // Pass only the settings this dedicated demo needs. Do not inherit SMTP credentials.
        let original = ProcessInfo.processInfo.environment
        var env = [String: String]()
        for key in ["HOME", "TMPDIR", "USER", "LANG", "LC_ALL", "PATH", "LOGNAME"] {
            if let value = original[key] { env[key] = value }
        }
        env["NEXUS_DATA_DIR"] = options.data.path
        env["NEXUS_STATIC_DIR"] = options.web.path
        env["NEXUS_PORT"] = String(options.port)
        let optIn = !options.headless && fs.fileExists(atPath: options.enableAI.path)
        env["NEXUS_AI_ENABLED"] = optIn ? "1" : "0"
        child.environment = env
        let pipe = Pipe()
        child.standardInput = pipe
        let output = try logHandle()
        defer { try? output.close() }
        let announcements = Pipe()
        child.standardOutput = announcements
        child.standardError = output
        child.currentDirectoryURL = options.data
        try child.run()
        input = pipe
        process = child
        return announcements
    }

    private func readPort(_ channel: Pipe) throws {
        // The child holds an already bound listener before it writes this line.
        // No HTTP probe is sent to a process that happens to own the preferred port.
        let handle = channel.fileHandleForReading
        defer { try? handle.close() }
        var fd = pollfd(fd: handle.fileDescriptor, events: Int16(POLLIN), revents: 0)
        let deadline = ProcessInfo.processInfo.systemUptime + 30
        var message = Data()
        while ProcessInfo.processInfo.systemUptime < deadline && ownerPID != 0 {
            let result = Darwin.poll(&fd, 1, 100)
            if result == 0 || (result < 0 && errno == EINTR) { continue }
            guard result > 0, fd.revents & Int16(POLLIN) != 0 else { break }
            let chunk = handle.availableData
            guard !chunk.isEmpty, chunk.count + message.count <= 48 else { break }
            message.append(chunk)
            if message.last != 10 { continue }
            guard let line = String(data: message, encoding: .ascii), line.hasPrefix("NEXUS_BOUND "),
                  let assigned = Int(line.dropFirst("NEXUS_BOUND ".count).dropLast()),
                  (1024...65535).contains(assigned), assigned != 8731 else { break }
            lock.lock()
            activePort = assigned
            lock.unlock()
            return
        }
        throw LaunchError("未能取得 1.3 版本机端口。请检查服务日志或是否已启动同一份应用。")
    }

    var ownerPID: Int32 {
        lock.lock()
        defer { lock.unlock() }
        guard let child = process, child.isRunning else { return 0 }
        return child.processIdentifier
    }

    func start() throws {
        if ownerPID == 0 {
            try readPort(spawn())
        }
        let deadline = ProcessInfo.processInfo.systemUptime + 35
        while ProcessInfo.processInfo.systemUptime < deadline {
            guard ownerPID != 0 else {
                throw LaunchError("本地服务已停止。请查看数据目录中的 service.log。")
            }
            if probe() == .ready && ownerPID != 0 { return }
            Thread.sleep(forTimeInterval: 0.12)
        }
        throw LaunchError("服务未能按时准备好，请查看数据目录中的 service.log。")
    }

    func shutdown() {
        lock.lock()
        stopping = true
        let child = process
        let pipe = input
        input = nil
        lock.unlock()
        http.invalidateAndCancel()
        guard let child else { return }
        try? pipe?.fileHandleForWriting.close()
        for _ in 0..<100 {
            if !child.isRunning { return }
            Thread.sleep(forTimeInterval: 0.075)
        }
        if child.isRunning { child.terminate() }
        for _ in 0..<40 {
            if !child.isRunning { return }
            Thread.sleep(forTimeInterval: 0.075)
        }
        if child.isRunning { _ = Darwin.kill(child.processIdentifier, SIGKILL) }
    }
}

@MainActor
final class MenuController: NSObject, NSApplicationDelegate {
    let service: ServiceSupervisor
    private var status: NSStatusItem!
    private let state = NSMenuItem(title: "正在启动本地服务…", action: nil, keyEquivalent: "")
    private let open = NSMenuItem(title: "打开 1.3 版工作台", action: nil, keyEquivalent: "o")
    private let folder = NSMenuItem(title: "打开数据目录", action: nil, keyEquivalent: "")
    private let ai = NSMenuItem(title: "允许使用本机 qwen-fast", action: nil, keyEquivalent: "")
    private let quit = NSMenuItem(title: "退出脉络 1.3 版", action: nil, keyEquivalent: "q")
    private var loading = false
    private var quitting = false

    init(_ service: ServiceSupervisor) { self.service = service }

    func applicationDidFinishLaunching(_ notification: Notification) {
        status = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
        let icon = Bundle.main.url(forResource: "Nexus13", withExtension: "icns").flatMap(NSImage.init(contentsOf:))
            ?? NSImage(systemSymbolName: "tray.and.arrow.down", accessibilityDescription: "脉络 1.3 版")
        icon?.size = NSSize(width: 21, height: 21)
        icon?.isTemplate = false
        status.button?.image = icon
        status.button?.toolTip = "脉络 Nexus 1.3"
        let menu = NSMenu()
        menu.autoenablesItems = false
        let heading = NSMenuItem(title: "脉络 Nexus 1.3 · 文件关系", action: nil, keyEquivalent: "")
        heading.isEnabled = false
        state.isEnabled = false
        menu.addItem(heading)
        menu.addItem(state)
        menu.addItem(.separator())
        open.action = #selector(showWorkspace)
        folder.action = #selector(openFolder)
        ai.action = #selector(toggleModel)
        ai.toolTip = "重启后生效。仅在本机已有该模型时启用，不会下载模型。"
        quit.action = #selector(stopApp)
        for item in [open, folder, ai] {
            item.target = self
            menu.addItem(item)
        }
        menu.addItem(.separator())
        quit.target = self
        menu.addItem(quit)
        status.menu = menu
        refreshModelState()
        showWorkspace()
    }

    private func refreshModelState() {
        ai.state = FileManager.default.fileExists(atPath: service.options.enableAI.path) ? .on : .off
        ai.isEnabled = service.ownerPID > 0
        folder.isEnabled = FileManager.default.fileExists(atPath: service.options.data.path)
    }

    private func alert(_ message: String) {
        NSApp.activate(ignoringOtherApps: true)
        let popup = NSAlert()
        popup.alertStyle = .warning
        popup.messageText = "脉络 Nexus 1.3"
        popup.informativeText = message
        popup.addButton(withTitle: "知道了")
        popup.runModal()
    }

    @objc func showWorkspace() {
        guard !loading && !quitting else { return }
        loading = true
        state.title = "正在连接本地服务…"
        open.isEnabled = false
        let supervisor = service
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            let result = Result { try supervisor.start() }
            DispatchQueue.main.async { [weak self] in
                guard let self, !self.quitting else { return }
                self.loading = false
                self.open.isEnabled = true
                self.refreshModelState()
                switch result {
                case .success:
                    self.state.title = "运行中 · 127.0.0.1:\(supervisor.port)"
                    self.folder.isEnabled = true
                    self.quit.title = "退出脉络 1.3 版并关闭本地服务"
                    NSWorkspace.shared.open(supervisor.address)
                case .failure(let error):
                    self.state.title = "服务暂不可用 · 可重新打开"
                    self.alert(error.localizedDescription)
                }
            }
        }
    }

    @objc func openFolder() {
        NSWorkspace.shared.open(service.options.data)
    }

    @objc func toggleModel() {
        do {
            if ai.state == .off {
                try Data().write(to: service.options.enableAI, options: .atomic)
            } else {
                try FileManager.default.removeItem(at: service.options.enableAI)
            }
            refreshModelState()
            state.title = "模型设置已保存，重启应用后生效"
        } catch {
            alert("未能保存模型设置。请检查数据目录写入权限。")
        }
    }

    @objc func stopApp() { NSApp.terminate(nil) }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        showWorkspace()
        return true
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if quitting { return .terminateLater }
        quitting = true
        state.title = "正在关闭本地服务…"
        let supervisor = service
        DispatchQueue.global(qos: .userInitiated).async {
            supervisor.shutdown()
            DispatchQueue.main.async { NSApp.reply(toApplicationShouldTerminate: true) }
        }
        return .terminateLater
    }
}

@main struct Launcher {
    @MainActor static func main() {
        do {
            let options = try Options()
            let service = ServiceSupervisor(options)
            if options.headless {
                defer { service.shutdown() }
                try service.start()
                print("NEXUS_READY \(service.port) \(service.ownerPID)")
                fflush(stdout)
                while let line = readLine() {
                    if line == "quit" { break }
                }
                return
            }
            let app = NSApplication.shared
            app.setActivationPolicy(.accessory)
            let controller = MenuController(service)
            app.delegate = controller
            withExtendedLifetime(controller) { app.run() }
        } catch {
            fputs("Nexus: \(error.localizedDescription)\n", stderr)
            exit(1)
        }
    }
}
