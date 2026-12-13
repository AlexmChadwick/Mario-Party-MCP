import AppKit
import SwiftUI

let project = URL(
  fileURLWithPath: Bundle.main.object(forInfoDictionaryKey: "PartyProject") as! String)
let boards = try! JSONDecoder().decode(
  [[Board]].self,
  from: Data(contentsOf: Bundle.main.url(forResource: "Boards", withExtension: "json")!))
let names = ["Astra", "Sol", "Terra", "Luna"]

struct Board: Decodable {
  let name, tip: String
}

enum Kind: String, Codable, CaseIterable {
  case cpu, open, codex, shared, saved, api
  var title: String {
    switch self {
    case .cpu: return "Master CPU"
    case .open: return "Open seat"
    case .codex: return "Codex thread"
    case .shared: return "Shared key"
    case .saved: return "Saved API"
    case .api: return "OpenAI API"
    }
  }
}

struct Seat: Codable {
  var kind: Kind = .cpu
  var thread = "", model = "", key = ""
  static func validModel(_ input: String) -> Bool {
    let model = input.trimmingCharacters(in: .whitespacesAndNewlines)
    return !model.lowercased().hasPrefix("sk-")
      && model.range(of: "^[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,119}$", options: .regularExpression) != nil
  }
  var valid: Bool {
    switch kind {
    case .shared: return Self.validModel(model)
    case .api: return Self.validModel(model) && !key.isEmpty
    case .codex:
      return UUID(uuidString: thread.trimmingCharacters(in: .whitespacesAndNewlines)) != nil
    default: return true
    }
  }
  var details: String {
    switch kind {
    case .api: return model.isEmpty ? "Enter model and key" : model
    case .shared: return model.isEmpty ? "Set up Shared key" : model
    case .saved: return "Local OpenAI profile"
    case .open: return "Invite via Codex or MCP"
    case .codex: return valid ? "Auto-wake enabled" : "Enter thread ID"
    case .cpu: return "Game AI"
    }
  }
  var request: Seat {
    switch kind {
    case .shared: return Seat(kind: .shared, model: model)
    case .api: return Seat(kind: .api, model: model, key: key)
    case .codex: return Seat(kind: .codex, thread: thread)
    default: return Seat(kind: kind)
    }
  }
}

struct Launch: Encodable {
  let game, index, limit, turns: Int
  let mode: String
  let seats: [Seat]
  let record: Recording
  let folder, resume: String
  let sharedKey: String?
}
struct Score: Decodable {
  let port, stars, coins: Int
  let character: String
}
struct Player: Decodable {
  let mode: String
  let calls: Int
  let error: String?
  let retry, retrySeconds: Int
  let retryReason: String
}
struct Thought: Decodable {
  let move, reason: String
  let plan: String?
  let turn: Int
}
struct Hotel: Decodable {
  let location: String
  let owner: String?
  let invested: [String: Int]
  let value, space, total: Int
  let locked: Bool
}
struct Status: Decodable {
  let hotels: [Hotel]?
  let dkBowser: String?
  let choosing: Bool?
  let retryID: String?
  let thoughts: [String: Thought]
  let selectedGame: Int
  let selectedBoard: String
  let recording: String
  let apiCallLimitPerSeat, completedTurn: Int
  let attempts: [String: Int]
  let captured, saved: Int
  let blocked: Bool
  let code, phase, activity, path, notice: String
  let turn, total, frame: Int
  let active: String?
  let waitingFor: [String]
  let players: [String: Player?]
  let paused, guide, testComplete: Bool
  let scores: [Score]
  func player(_ name: String) -> Player? { players[name] ?? nil }
  var issue: String? {
    if !notice.isEmpty { return notice }
    if let a = active, let err = player(a)?.error { return err }
    return nil
  }
  var headline: String {
    if testComplete { return "Test complete" }
    if activity == "Results ready" { return activity }
    if paused { return "Paused" }
    if let a = active, player(a)?.error != nil { return "\(a) needs help" }
    if let a = active, let p = player(a), p.retry > 0 {
      return "\(a)  •  Retry \(p.retry) of 5"
    }
    if !waitingFor.isEmpty { return "Waiting for players" }
    if guide { return "Board tour" }
    if !activity.isEmpty { return activity }
    if let a = active { return "\(a)’s turn" }
    return phase == "results" ? "Results" : "On the board"
  }
}

final class Match: ObservableObject {
  @Published var record: Recording = .off
  @Published var folder = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(
    "Movies/Party Watch"
  ).path
  @Published var resume = ""
  @Published var lastOutput: URL?
  @Published var pendingNarration: URL?
  @Published var voiceoverShown = false
  @Published var game = 3
  @Published var index = 0
  let vault: KeyStore
  let preferences: UserDefaults
  @Published var defaultModel: String
  @Published var hasSharedKey: Bool
  @Published var seats = [Seat](repeating: Seat(), count: 4) {
    didSet {
      guard resume.isEmpty else { return }
      // Never encode Seat into defaults. It can hold session-only secrets.
      let models = seats.map { $0.kind == .shared && Seat.validModel($0.model) ? $0.model : "" }
      preferences.set(models, forKey: "sharedPlayers")
    }
  }
  init(vault: KeyStore = .shared, preferences: UserDefaults = .standard) {
    self.vault = vault
    self.preferences = preferences
    let model = preferences.string(forKey: "sharedModel") ?? ""
    self.defaultModel = model
    self.hasSharedKey = !model.isEmpty && (try? vault.exists()) == true
    if let values = preferences.stringArray(forKey: "sharedPlayers"), values.count == 4 {
      self.seats = values.map { Seat.validModel($0) ? Seat(kind: .shared, model: $0) : Seat() }
    }
  }
  @Published var turns = 20
  var isTest: Bool { turns == 2 }
  @Published var limit = 2000
  @Published var mode = "off"
  @Published var sidebar = true
  @Published var running = false
  @Published var status: Status?
  @Published var error: String?
  var process: Process?
  var input: FileHandle?
  @Published private(set) var ending = false
  var apiCount: Int { seats.filter { [.api, .saved, .shared].contains($0.kind) }.count }
  var codexCount: Int { seats.filter { $0.kind == .codex }.count }
  var isMetered: Bool { apiCount + codexCount > 0 }
  var board: Board { boards[game - 1][index] }
  var preview: NSImage? {
    if game == 8 { return NSImage(contentsOf: project.appendingPathComponent(".local/tycoon.jpg")) }
    return NSImage(contentsOf: project.appendingPathComponent(".local/studio/\(game)-\(index).jpg"))
  }

  func start() {
    guard !running else { return }
    if game == 8 && seats.contains(where: { $0.kind == .open || $0.kind == .codex }) {
      error = "Choose API or CPU players for Koopa’s Tycoon Town."
      return
    }
    guard seats.allSatisfy({ $0.valid }) else {
      error = "Finish setting up the highlighted players first."
      return
    }
    let p = Process()
    let writer = Pipe()
    let reader = Pipe()
    p.executableURL = project.appendingPathComponent(".venv/bin/python")
    p.arguments = ["-m", "party.studio"]
    p.currentDirectoryURL = project
    var env = ProcessInfo.processInfo.environment
    env["PATH"] = "/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"
    env.removeValue(forKey: "OPENAI_API_KEY")
    env.removeValue(forKey: "CODEX_THREAD_ID")
    #if UI_TEST
      env["PARTY_WATCH_TEST"] = "1"
    #endif
    p.environment = env
    p.standardInput = writer
    p.standardOutput = reader
    p.standardError = FileHandle.nullDevice
    ending = false
    error = nil
    do {
      let data = try launchData()
      try p.run()
      running = true
      process = p
      input = writer.fileHandleForWriting
      try input?.write(contentsOf: data + Data([10]))
      DispatchQueue.global(qos: .userInitiated).async {
        var buffer = Data()
        while true {
          let chunk = reader.fileHandleForReading.availableData
          if chunk.isEmpty { break }
          buffer.append(chunk)
          while let end = buffer.firstIndex(of: 10) {
            let line = Data(buffer[..<end])
            buffer.removeSubrange(...end)
            if let state = try? JSONDecoder().decode(Status.self, from: line) {
              DispatchQueue.main.async {
                if self.process === p {
                  self.status = state
                  if self.limit != state.apiCallLimitPerSeat {
                    self.limit = state.apiCallLimitPerSeat
                  }
                  if let folder = self.output { self.lastOutput = folder }
                }
              }
            } else if let failure = (try? JSONDecoder().decode([String: String].self, from: line))?[
              "failure"]
            {
              DispatchQueue.main.async { self.error = failure }
            }
          }
        }
        p.waitUntilExit()
        DispatchQueue.main.async {
          guard self.process === p else { return }
          if !self.ending && self.error == nil {
            self.error =
              "The match process ended. Use Resume to open the latest autosave. Check your recording folder for playable fragments."
          }
          if self.ending && self.error == nil && p.terminationStatus == 0
            && self.record.contains(.share), let folder = self.output
          {
            self.pendingNarration = folder
            self.voiceoverShown = true
          }
          self.process = nil
          self.input = nil
          if self.status != nil { self.resume = "" }
          self.status = nil
          self.running = false
        }
      }
    } catch let err as SharedKeyError {
      error = err.localizedDescription
    } catch {
      input = nil
      running = false
      self.error = "Couldn’t start the game. Check the project folder and Python environment."
    }
  }
  func send(_ action: String, _ value: String = "") {
    guard process?.isRunning == true else { return }
    if let data = try? JSONEncoder().encode(["action": action, "value": value, "name": value]) {
      try? input?.write(contentsOf: data + Data([10]))
    }
  }
  func stop() {
    ending = true
    send("close")
    try? input?.close()
    input = nil
  }
}

struct GameFrame: NSViewRepresentable {
  let path: String
  class Monitor: NSImageView {
    var timer: Timer?
    var last: Date?
    deinit { timer?.invalidate() }
    func watch(_ path: String) {
      imageScaling = .scaleProportionallyUpOrDown
      timer = Timer.scheduledTimer(withTimeInterval: 1 / 30.0, repeats: true) { [weak self] _ in
        guard let self, let attrs = try? FileManager.default.attributesOfItem(atPath: path),
          let stamp = attrs[.modificationDate] as? Date, stamp != self.last,
          let data = try? Data(contentsOf: URL(fileURLWithPath: path)),
          let frame = NSImage(data: data)
        else { return }
        self.last = stamp
        self.image = frame
      }
    }
    override var intrinsicContentSize: NSSize {
      NSSize(width: NSView.noIntrinsicMetric, height: NSView.noIntrinsicMetric)
    }
  }
  func makeNSView(context: Context) -> Monitor {
    let v = Monitor()
    v.watch(path)
    return v
  }
  func updateNSView(_ nsView: Monitor, context: Context) {}
}
