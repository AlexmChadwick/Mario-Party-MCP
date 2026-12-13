import SwiftUI

struct Recording: OptionSet, Codable, Hashable {
  let rawValue: Int
  init(rawValue: Int) { self.rawValue = rawValue }
  static let off: Self = []
  static let clean = Self(rawValue: 1)
  static let commentary = Self(rawValue: 2)
  static let share = Self(rawValue: 4)
  static let both: Self = [.clean, .commentary]
  static let all: Self = [.clean, .commentary, .share]
  // Keep the wire values from earlier autosaves.
  static let codes = [
    "off", "clean", "commentary", "both", "share", "cleanShare", "commentaryShare", "all",
  ]
  init(from decoder: Decoder) throws {
    let c = try decoder.singleValueContainer()
    let code = try c.decode(String.self)
    guard let bits = Self.codes.firstIndex(of: code) else {
      throw DecodingError.dataCorruptedError(in: c, debugDescription: "Unknown recording format.")
    }
    self.init(rawValue: bits)
  }
  func encode(to encoder: Encoder) throws {
    var c = encoder.singleValueContainer()
    try c.encode(Self.codes[rawValue])
  }
  var copies: Int {
    if isEmpty { return 0 }
    return max(1, intersection(.both).rawValue.nonzeroBitCount) + (contains(.share) ? 2 : 0)
  }
}
struct Save: Decodable, Identifiable {
  var id: String
  var game, index, turn, turns, limit: Int
  var record: Recording
  var folder: String
  var kinds: [Kind]
  var testComplete: Bool?
  var date: Date?
  var models: [String]?
  var completedTurn: Int?
  var points: [Save]?
  struct Parent: Decodable { let from: String }
  var branch: Parent?
  var label: String {
    if let completedTurn { return "End of turn \(completedTurn)" }
    return "Latest autosave"
  }
  static func all() -> [Save] {
    #if UI_TEST
      let root = project.appendingPathComponent(".local/test-matches")
    #else
      let root = project.appendingPathComponent(".local/matches")
    #endif
    let list =
      (try? FileManager.default.contentsOfDirectory(at: root, includingPropertiesForKeys: nil))
      ?? []
    func read(_ path: URL, id: String) -> Save? {
      let info = path.appendingPathComponent("info.json")
      guard let data = try? Data(contentsOf: info),
        var save = try? JSONDecoder().decode(Save.self, from: data),
        save.id == id, [1, 2, 3, 8].contains(save.game),
        boards[save.game - 1].indices.contains(save.index), save.kinds.count == 4
      else { return nil }
      save.date =
        (try? info.resourceValues(forKeys: [.contentModificationDateKey]))?.contentModificationDate
      return save
    }
    return list.compactMap { path -> Save? in
      guard var save = read(path, id: path.lastPathComponent) else { return nil }
      if let data = try? Data(contentsOf: path.appendingPathComponent("limit.json")),
        let cap = try? JSONDecoder().decode(Int.self, from: data), cap <= 10000
      {
        save.limit = max(save.limit, cap)
      }
      let turns = path.appendingPathComponent("turns")
      let folders =
        (try? FileManager.default.contentsOfDirectory(at: turns, includingPropertiesForKeys: nil))
        ?? []
      let points = folders.compactMap { item -> Save? in
        let id = save.id + "/turns/" + item.lastPathComponent
        guard var point = read(item, id: id), let turn = point.completedTurn,
          turn > 0, turn <= save.turns, Int(item.lastPathComponent) == turn
        else { return nil }
        point.limit = max(point.limit, save.limit)
        return point
      }.sorted { ($0.completedTurn ?? 0) > ($1.completedTurn ?? 0) }
      if save.testComplete == true && points.isEmpty { return nil }
      save.points = points
      return save
    }.sorted { ($0.date ?? .distantPast) > ($1.date ?? .distantPast) }
  }
}
extension Match {
  func load(_ s: Save) {
    resume = s.id
    index = 0
    game = s.game
    index = s.index
    turns = s.turns
    limit = s.limit
    record = s.record
    if !s.folder.isEmpty { folder = s.folder }
    seats = s.kinds.enumerated().map { i, k in
      if k == .api || k == .shared {
        var player = seats[i].kind == k ? seats[i] : Seat(kind: k)
        if let ids = s.models, ids.count == 4, Seat.validModel(ids[i]) {
          player.model = ids[i]
        } else if player.model.isEmpty && k == .shared {
          player.model = defaultModel
        }
        return player
      }
      return Seat(kind: k == .codex ? .open : k)
    }
  }
  func chooseFolder() {
    let panel = NSOpenPanel()
    panel.canChooseDirectories = true
    panel.canChooseFiles = false
    panel.canCreateDirectories = true
    panel.allowsMultipleSelection = false
    panel.prompt = "Save here"
    if panel.runModal() == .OK, let url = panel.url { folder = url.path }
  }
  var required: Double {
    let seconds = game == 8 ? 300 : 180
    let saves = game == 8 ? 64 * 1024 * 1024 : 0
    return 1 + Double(turns * (seconds * 400000 * record.copies + saves)) / 1_073_741_824
  }
  var free: Double {
    let fm = FileManager.default
    var path = folder
    if !fm.fileExists(atPath: path) { path = (path as NSString).deletingLastPathComponent }
    let available = (try? fm.attributesOfFileSystem(forPath: path)[.systemFreeSize]) as? NSNumber
    return (available?.doubleValue ?? 0) / 1_073_741_824
  }
  var output: URL? {
    guard let path = status?.recording, !path.isEmpty else { return nil }
    return URL(fileURLWithPath: path)
  }
}

struct StudioBackground: View {
  var body: some View {
    ZStack {
      LinearGradient(
        colors: [Color(rgb: 0x27265f), Color(rgb: 0x111934), Color(rgb: 0x0d1b34)],
        startPoint: .topLeading, endPoint: .bottomTrailing)
      RadialGradient(
        colors: [Color(rgb: 0x5687fc).opacity(0.23), Color.clear], center: .topTrailing,
        startRadius: 0, endRadius: 650)
      Canvas { context, size in
        for i in 0...130 {
          let x = CGFloat(i * 223 % 997) / 997 * size.width
          let y = CGFloat(i * i * 73 % 671) / 671 * size.height
          let radius = CGFloat((i % 3) + 1) / 2
          context.fill(
            Path(ellipseIn: CGRect(x: x, y: y, width: radius * 2, height: radius * 2)),
            with: .color(.white.opacity(0.18)))
          if i % 9 == 1 {
            var p = Path()
            p.move(to: CGPoint(x: x - 5, y: y))
            p.addLine(to: CGPoint(x: x + 5, y: y))
            p.move(to: CGPoint(x: x, y: y - 5))
            p.addLine(to: CGPoint(x: x, y: y + 5))
            context.stroke(p, with: .color(.white.opacity(0.25)), lineWidth: 1.4)
          }
        }
      }.allowsHitTesting(false)
    }.ignoresSafeArea()
  }
}

struct RecordStrip: View {
  @ObservedObject var match: Match
  @State private var amount: Double = 0
  func update() { amount = match.free }
  func choice(_ bit: Recording, _ label: String, _ icon: String, _ tip: String) -> some View {
    let selected = match.record.contains(bit)
    return Button {
      match.record.formSymmetricDifference(bit)
      update()
    } label: {
      Label(label, systemImage: selected ? "checkmark.circle.fill" : icon)
        .font(roundFont(13)).lineLimit(1).fixedSize().padding(.horizontal, 10).frame(height: 32)
        .foregroundStyle(selected ? Color.ink : .white)
        .background(selected ? Color.gold : Color.white.opacity(0.11), in: Capsule())
        .contentShape(Capsule())
    }.buttonStyle(.plain).help(tip)
      .accessibilityValue(selected ? "Included" : "Off")
      #if UI_TEST
        .background(
          GeometryReader { proxy in
            Color.clear.onChange(of: proxy.frame(in: .global), initial: true) { _, rect in
              Preview.gameRects[10 + bit.rawValue] = rect
            }
            .allowsHitTesting(false)
          })
      #endif
  }
  var body: some View {
    HStack(spacing: 12) {
      Label("Record", systemImage: "record.circle").font(roundFont(16, .heavy))
      HStack(spacing: 6) {
        choice(.clean, "Clean", "gamecontroller.fill", "4:3 gameplay with game audio only")
        choice(
          .commentary, "Sidebar", "sidebar.right", "16:9 gameplay with scores and public commentary"
        )
        choice(
          .share, "Narrated", "waveform",
          "Create a 4:3 voiceover after Save & end. Requires published moves.")
        Button(match.record == .all ? "Clear" : "All three") {
          match.record = match.record == .all ? .off : .all
          update()
        }.buttonStyle(.plain).font(roundFont(13, .heavy)).foregroundStyle(Color.gold)
          .frame(width: 65, height: 32)
          #if UI_TEST
            .background(
              GeometryReader { proxy in
                Color.clear.onChange(of: proxy.frame(in: .global), initial: true) { _, rect in
                  Preview.gameRects[17] = rect
                }
                .allowsHitTesting(false)
              })
          #endif
      }
      Spacer(minLength: 4)
      if match.record == .off {
        Text("Off  •  Pick any combination").font(roundFont(13)).foregroundStyle(
          Color(rgb: 0xc0cbed))
      } else {
        Button {
          match.chooseFolder()
          update()
        } label: {
          VStack(alignment: .trailing, spacing: 4) {
            Label(URL(fileURLWithPath: match.folder).lastPathComponent, systemImage: "folder.fill")
              .font(roundFont(14)).lineLimit(1).truncationMode(.middle)
            Text(String(format: "%.1f GiB free  •  %.1f needed", amount, match.required)).font(
              roundFont(12)
            ).monospacedDigit().foregroundStyle(
              amount < match.required ? .gold : Color(rgb: 0x95f4cf))
          }
        }.buttonStyle(.plain).help("Choose recording folder")
      }
    }.padding(.horizontal, 20).frame(height: 64).foregroundStyle(.white)
      .background(Color.white.opacity(0.09), in: RoundedRectangle(cornerRadius: 18))
      .overlay(RoundedRectangle(cornerRadius: 18).stroke(.white.opacity(0.20), lineWidth: 1))
      .onAppear { update() }.onChange(of: match.folder) { update() }
  }
}

struct Saves: View {
  @ObservedObject var match: Match
  @Environment(\.dismiss) var dismiss
  @State var saves = Save.all()
  var body: some View {
    VStack(alignment: .leading, spacing: 17) {
      Text("Resume a match").font(roundFont(24, .heavy))
      Text(
        "Choose the latest save or the end of a turn, after the minigame. Each recovery opens paused in a new room with its own recording. The original stays intact."
      ).font(roundFont(14, .medium)).fixedSize(horizontal: false, vertical: true)
      if saves.isEmpty {
        Text("No matches saved yet.").foregroundStyle(.secondary)
      } else {
        ScrollView {
          ForEach(saves) { s in
            HStack {
              VStack(alignment: .leading, spacing: 4) {
                Text("Party \(s.game)  •  \(boards[s.game-1][s.index].name)  •  \(s.id.prefix(6))")
                  .font(roundFont(15))
                Text(
                  "\(s.turns == 2 ? "Test round" : "Turn") \(s.turn) of \(s.turns)  •  \(s.date?.formatted() ?? "")"
                ).font(
                  roundFont(13, .medium)
                ).foregroundStyle(.secondary)
                if let source = s.branch?.from {
                  Text(
                    "Branch of " + String(source.prefix(6))
                      + (source.contains("/turns/") ? " after turn " + source.suffix(2) : "")
                  ).font(roundFont(11)).foregroundStyle(Color.soft)
                }
              }
              Spacer()
              Menu {
                if s.testComplete != true {
                  Button("Latest autosave") {
                    match.load(s)
                    dismiss()
                  }
                  Divider()
                }
                ForEach(s.points ?? []) { point in
                  Button(point.label + (point.testComplete == true ? "  •  Review" : "")) {
                    match.load(point)
                    dismiss()
                  }
                }
              } label: {
                Text((s.points ?? []).isEmpty ? "Latest save" : "Choose turn")
              }.frame(width: 146)
            }.padding(.vertical, 8)
            Divider()
          }
        }.frame(maxHeight: 310)
      }
      Text(
        "API players resume with their saved goals, moves and model IDs. Paid requests across branches still count. External chats keep their own history. Use fresh chats if you rewind."
      ).font(roundFont(13, .medium)).foregroundStyle(Color.soft).fixedSize(
        horizontal: false, vertical: true)
      HStack {
        Spacer()
        Button("Close") { dismiss() }.keyboardShortcut(.cancelAction)
      }
    }.padding(24).frame(width: 570).foregroundStyle(Color.ink)
  }
}
