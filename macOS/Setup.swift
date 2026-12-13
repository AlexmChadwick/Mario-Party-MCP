import SwiftUI

extension Color {
  init(rgb: Int) {
    self.init(
      red: Double(rgb >> 16 & 255) / 255, green: Double(rgb >> 8 & 255) / 255,
      blue: Double(rgb & 255) / 255)
  }
  static let ink = Color(rgb: 0x192244), soft = Color(rgb: 0x55607a), gold = Color(rgb: 0xffcf42),
    coral = Color(rgb: 0xf6584c)
}
let colors = [
  Color(rgb: 0x9664ec), Color(rgb: 0xffb927), Color(rgb: 0x32bc92), Color(rgb: 0x548def),
]
let symbols = ["sparkles", "sun.max.fill", "leaf.fill", "moon.stars.fill"]
func roundFont(_ size: CGFloat, _ weight: Font.Weight = .bold) -> Font {
  .system(size: size, weight: weight, design: .rounded)
}

struct Badge: View {
  let i: Int
  var body: some View {
    Image(systemName: symbols[i]).font(.system(size: 20, weight: .bold)).foregroundStyle(
      i == 1 ? Color.ink : Color.white
    )
    .frame(width: 42, height: 42).background(colors[i], in: Circle()).overlay(
      Circle().stroke(.white.opacity(0.7), lineWidth: 2)
    ).shadow(color: .ink.opacity(0.10), radius: 3, y: 2)
  }
}
struct PressStyle: ButtonStyle {
  var fill: Color = .gold
  func makeBody(configuration: Configuration) -> some View {
    configuration.label.font(roundFont(16, .heavy)).foregroundStyle(Color.ink)
      .padding(.horizontal, 18).frame(height: 42)
      .background {
        Capsule().fill(fill).shadow(color: .ink, radius: 0, y: configuration.isPressed ? 0 : 4)
      }
      .overlay(Capsule().stroke(Color.ink, lineWidth: 2.5))
      .offset(y: configuration.isPressed ? 3 : 0)
  }
}
extension View {
  func card() -> some View {
    background {
      RoundedRectangle(cornerRadius: 24).fill(Color(rgb: 0xfafaff)).shadow(
        color: .black.opacity(0.2), radius: 14, y: 7)
    }
    .overlay(RoundedRectangle(cornerRadius: 24).stroke(.white.opacity(0.86), lineWidth: 1.5))

  }
}
struct SectionTitle: View {
  let symbol, title: String
  init(_ symbol: String, _ title: String) {
    self.symbol = symbol
    self.title = title
  }
  var body: some View {
    Label(title, systemImage: symbol).font(roundFont(21, .heavy)).foregroundStyle(Color.ink)
  }
}
extension Kind {
  static func options(for game: Int) -> [Kind] {
    game == 8 ? [.cpu, .shared, .saved, .api] : allCases
  }
  func title(for game: Int) -> String {
    game == 8 && self == .cpu ? "Very Hard CPU" : title
  }
}

struct SeatEdit: View {
  let game: Int
  @Binding var target: Seat
  let i: Int
  let initial: Kind?
  let defaultModel: String
  @State private var draft = Seat()
  @Environment(\.dismiss) var dismiss
  var body: some View {
    VStack(alignment: .leading, spacing: 17) {
      HStack {
        Badge(i: i)
        Text(names[i]).font(roundFont(24, .heavy))
        Spacer()
        Text("Player \(i+1)").foregroundStyle(Color.soft)
      }
      Picker("Play using", selection: $draft.kind) {
        ForEach(Kind.options(for: game), id: \.self) { Text($0.title(for: game)).tag($0) }
      }
      switch draft.kind {
      case .cpu: Text("The game’s own CPU handles the board and minigames. No account required.")
      case .open:
        Text(
          "Start the room, then copy this seat’s invitation into a dedicated Codex chat or join from another MCP client. Play waits until all seats are filled."
        )
      case .shared:
        Text(
          "This player uses the OpenAI key in Keychain. Manage it with Shared key on the setup screen."
        )
        TextField("Model ID", text: $draft.model)
      case .saved:
        Text(
          "Use \(names[i])’s saved OpenAI profile from Configure API Players.command. Requests cost money and use this match’s per-player limit."
        )
        Button("Show profile setup in Finder") {
          NSWorkspace.shared.activateFileViewerSelecting([
            project.appendingPathComponent("Configure API Players.command")
          ])
        }
      case .codex:
        Text(
          "Use a separate local Codex chat for this player. Ask it to run printenv CODEX_THREAD_ID and enter the UUID here. Each automatic wake uses Codex usage."
        )
        TextField("Dedicated thread UUID", text: $draft.thread)
      case .api:
        Text(
          "Choose an OpenAI model with image input and Structured Outputs. The app keeps this key in memory until you clear it or quit."
        )
        TextField("Model ID", text: $draft.model)
        SecureField("API key", text: $draft.key)
      }
      if [.api, .saved, .shared].contains(draft.kind) {
        Label(
          "All API players receive the same instructions and board information. Each keeps a separate goal and move history.",
          systemImage: "equal.circle"
        )
        .foregroundStyle(Color.soft).fixedSize(horizontal: false, vertical: true)
      }
      Divider()
      HStack {
        Button("Cancel") { dismiss() }.keyboardShortcut(.cancelAction)
        Spacer()
        Button("Save player") {
          target = draft.request
          dismiss()
        }.keyboardShortcut(.defaultAction).disabled(!draft.valid)
      }
    }.onChange(of: draft.kind) {
      if draft.kind == .shared && draft.model.isEmpty { draft.model = defaultModel }
    }
    .font(roundFont(14, .medium)).foregroundStyle(Color.ink).textFieldStyle(.roundedBorder)
    .controlSize(.large)
    .fixedSize(horizontal: false, vertical: true).padding(28).frame(width: 460).onAppear {
      draft = target
      if let initial { draft.kind = initial }
      if draft.kind == .shared && draft.model.isEmpty { draft.model = defaultModel }
    }
  }
}

struct PlayerRow: View {
  @ObservedObject var match: Match
  let i: Int
  @State private var editing = false
  @State private var choosing = false
  @State private var pending: Kind?
  @State private var manageKey = false
  var body: some View {
    let seat = match.seats[i]
    HStack(spacing: 12) {
      Badge(i: i)
      VStack(alignment: .leading, spacing: 2) {
        Text(names[i]).font(roundFont(17, .heavy))
        Text(seat.details).font(roundFont(12, .semibold)).foregroundStyle(
          seat.valid ? Color.soft : Color.red
        ).lineLimit(1)
      }
      Spacer()
      Button {
        choosing = true
      } label: {
        HStack {
          Text(seat.kind.title(for: match.game))
          Spacer()
          Image(systemName: "chevron.down").font(.caption.bold())
        }
        .font(roundFont(13)).padding(.horizontal, 12).frame(width: 142, height: 32)
        .background(colors[i].opacity(0.16), in: Capsule())
      }.buttonStyle(.plain).popover(isPresented: $choosing) {
        VStack(alignment: .leading, spacing: 4) {
          ForEach(Kind.options(for: match.game), id: \.self) { k in
            Button {
              choosing = false
              if k == .shared {
                if match.hasSharedKey {
                  match.seats[i] = Seat(kind: .shared, model: match.defaultModel)
                } else {
                  manageKey = true
                }
              } else if k == .api || k == .codex {
                editing = true
                pending = k
              } else {
                match.seats[i] = Seat(kind: k)
              }
            } label: {
              HStack {
                Text(k.title(for: match.game))
                Spacer()
                if k == seat.kind { Image(systemName: "checkmark") }
              }
              .padding(.horizontal, 10).frame(width: 175, height: 32).contentShape(Rectangle())
              .background(
                k == seat.kind ? colors[i].opacity(0.2) : .clear,
                in: RoundedRectangle(cornerRadius: 9))
            }.buttonStyle(.plain)
          }
        }.padding(9)
      }
      Button {
        pending = nil
        editing = true
      } label: {
        Image(systemName: "slider.horizontal.3").font(.system(size: 16, weight: .bold)).frame(
          width: 28, height: 32)
      }
      .buttonStyle(.plain).help("Configure \(names[i])")
    }.frame(height: 57).sheet(isPresented: $editing) {
      SeatEdit(
        game: match.game, target: $match.seats[i], i: i, initial: pending,
        defaultModel: match.defaultModel)
    }.sheet(isPresented: $manageKey) { SharedKeySheet(match: match, player: i) }
  }
}
struct BoardPicker: View {
  @State private var choosing = false
  @ObservedObject var match: Match
  var body: some View {
    let choices = boards[match.game - 1]
    VStack(alignment: .leading, spacing: 12) {
      HStack {
        SectionTitle("map.fill", "Game board")
        Spacer()
        Text("\(match.index+1) / \(choices.count)").font(roundFont(13)).foregroundStyle(Color.soft)
      }
      HStack(spacing: 8) {
        ForEach([1, 2, 3, 8], id: \.self) { g in
          Button {
            guard match.game != g else { return }
            match.resume = ""
            match.index = 0
            match.game = g
          } label: {
            Text("Party \(g)").font(roundFont(15, .heavy)).frame(maxWidth: .infinity).frame(
              height: 34
            )
            .foregroundStyle(match.game == g ? Color.white : .ink)
            .background(
              match.game == g ? Color(rgb: 0x5547c4) : Color(rgb: 0xe9edfa), in: Capsule()
            )
            .contentShape(Rectangle())
          }.buttonStyle(.plain).help("Mario Party \(g)")
            #if UI_TEST
              .background(
                GeometryReader { proxy in
                  Color.clear.onChange(of: proxy.frame(in: .global), initial: true) { _, rect in
                    Preview.gameRects[g] = rect
                  }
                  .allowsHitTesting(false)
                })
            #endif
        }
      }
      GeometryReader { geo in
        ZStack {
          Color.ink
          if let photo = match.preview {
            Image(nsImage: photo).resizable().interpolation(.none).scaledToFill().scaleEffect(1.12)
              .frame(width: geo.size.width, height: geo.size.height).allowsHitTesting(false)
          }
          LinearGradient(
            colors: [.clear, .ink.opacity(0.85)], startPoint: .center, endPoint: .bottom
          ).allowsHitTesting(false)
          HStack {
            arrow(-1)
            Spacer()
            arrow(1)
          }.padding(12).opacity(choices.count == 1 ? 0 : 1).disabled(choices.count == 1)
          VStack {
            Spacer()
            Button {
              choosing = true
            } label: {
              HStack(spacing: 9) {
                Text(match.board.name).font(roundFont(22, .heavy)).lineLimit(1).minimumScaleFactor(
                  0.7)
                Image(systemName: "chevron.down.circle.fill").font(.system(size: 16, weight: .bold))
              }.foregroundStyle(.white).padding(13)
            }.buttonStyle(.plain).popover(isPresented: $choosing) {
              VStack(alignment: .leading, spacing: 5) {
                ForEach(choices.indices, id: \.self) { j in
                  Button {
                    if j != match.index { match.resume = "" }
                    match.index = j
                    choosing = false
                  } label: {
                    HStack {
                      Text(choices[j].name)
                      Spacer()
                      if j == match.index { Image(systemName: "checkmark") }
                    }
                    .padding(.horizontal, 10).frame(width: 240, height: 30).contentShape(
                      Rectangle()
                    )
                    .background(
                      j == match.index ? Color.gold.opacity(0.35) : .clear,
                      in: RoundedRectangle(cornerRadius: 8))
                  }.buttonStyle(.plain)
                }
              }.padding(10)
            }
          }
        }.frame(width: geo.size.width, height: geo.size.height).clipShape(
          RoundedRectangle(cornerRadius: 15)
        )
        .overlay(RoundedRectangle(cornerRadius: 15).stroke(Color.ink, lineWidth: 2))
      }.frame(height: 191).contentShape(Rectangle())
      Text(match.board.tip).font(roundFont(14, .medium)).lineSpacing(2).foregroundStyle(Color.soft)
        .fixedSize(horizontal: false, vertical: true).frame(
          maxWidth: .infinity, alignment: .leading)
      Spacer(minLength: 0)
      HStack {
        Text("Turns").font(roundFont(14))
        Spacer()
        ForEach([2, 20, 35, 50], id: \.self) { n in
          Button {
            guard match.turns != n else { return }
            match.resume = ""
            match.turns = n
          } label: {
            Text(n == 2 ? "2-turn test" : "\(n)")
              .font(roundFont(14, .heavy)).frame(width: n == 2 ? 108 : 48, height: 32)
              .foregroundStyle(match.turns == n ? Color.white : .ink)
              .background(
                match.turns == n ? Color(rgb: 0x5547c4) : Color(rgb: 0xe9edfa), in: Capsule()
              )
              .contentShape(Rectangle())
          }.buttonStyle(.plain)
            .accessibilityAddTraits(match.turns == n ? .isSelected : [])
            .help(
              n == 2
                ? "Play the first two rounds of a 20-turn game, then stop automatically."
                : "\(n) turns"
            )
            #if UI_TEST
              .background(
                GeometryReader { proxy in
                  Color.clear.onChange(of: proxy.frame(in: .global), initial: true) { _, rect in
                    Preview.gameRects[30 + n] = rect
                  }
                  .allowsHitTesting(false)
                })
            #endif
        }
      }
    }.padding(22).frame(width: 405, height: 450).card()
  }
  func arrow(_ step: Int) -> some View {
    Button {
      match.resume = ""
      let count = boards[match.game - 1].count
      match.index = (match.index + step + count) % count
    } label: {
      Image(systemName: step == 1 ? "chevron.right" : "chevron.left").font(
        .system(size: 15, weight: .black)
      )
      .frame(width: 34, height: 34).background(.white, in: Circle()).overlay(
        Circle().stroke(.white.opacity(0.7), lineWidth: 2)
      ).shadow(color: .ink.opacity(0.10), radius: 3, y: 2)
    }.buttonStyle(.plain).help(step == 1 ? "Next board" : "Previous board")
  }
}
struct Setup: View {
  @ObservedObject var match: Match
  @State private var confirm = false
  @State private var showLimit = false
  @State private var saves = false
  @State private var manageKey = false
  var body: some View {
    VStack(spacing: 15) {
      HStack(spacing: 12) {
        Image(systemName: "die.face.5.fill").font(.system(size: 35, weight: .heavy))
          .foregroundStyle(.white, Color.coral).symbolRenderingMode(.palette).rotationEffect(
            .degrees(-13))
        HStack(spacing: 5) {
          Text("Party")
          Text("Watch").foregroundStyle(Color.gold)
        }.font(roundFont(31, .black))
        Image(systemName: "sparkles").font(.title3.bold()).foregroundStyle(Color.gold)
        Spacer()
        if let url = match.lastOutput {
          Button {
            NSWorkspace.shared.open(url)
          } label: {
            Label("Last recording", systemImage: "film.stack")
          }
        }
        Button {
          match.voiceoverShown = true
        } label: {
          Label("Voiceover", systemImage: "waveform")
        }
        Button {
          manageKey = true
        } label: {
          Label(
            "Shared key", systemImage: match.hasSharedKey ? "checkmark.shield.fill" : "key.fill")
        }.sheet(isPresented: $manageKey) { SharedKeySheet(match: match) }
        Button {
          saves = true
        } label: {
          Label("Resume", systemImage: "clock.arrow.circlepath")
        }
        .sheet(isPresented: $saves) { Saves(match: match) }
        Button {
          NSWorkspace.shared.open(project.appendingPathComponent(match.game == 8 ? "TYCOON.md" : "MULTIPLAYER.md"))
        } label: {
          Label("Guide", systemImage: "questionmark.circle")
        }
      }.buttonStyle(.plain).font(roundFont(14)).foregroundStyle(.white)
      HStack(spacing: 22) {
        BoardPicker(match: match)
        VStack(alignment: .leading, spacing: 4) {
          HStack {
            SectionTitle("person.2.fill", "Players")
            Spacer()
            Menu("Set all") {
              Button(Kind.cpu.title(for: match.game)) {
                match.seats = [Seat](repeating: Seat(), count: 4)
              }
              if match.game != 8 {
                Button("Open seats") {
                  match.seats = [Seat](repeating: Seat(kind: .open), count: 4)
                }
              }
              Button("Shared OpenAI key") {
                if match.hasSharedKey {
                  match.seats = match.seats.map { _ in
                    Seat(kind: .shared, model: match.defaultModel)
                  }
                } else {
                  manageKey = true
                }
              }
              if match.hasSharedKey {
                Button("Match model IDs to player names") {
                  match.seats = ["gpt-6.3-astra", "gpt-6.2-sol", "gpt-6.1-terra", "gpt-6-luna"].map
                  {
                    Seat(kind: .shared, model: $0)
                  }
                }
              }
              Button("Saved API profiles") {
                match.seats = [Seat](repeating: Seat(kind: .saved), count: 4)
              }
            }.fixedSize()
          }.padding(.bottom, 6)
          ForEach(0..<4, id: \.self) { i in
            PlayerRow(match: match, i: i)
            Divider()
          }
          Spacer(minLength: 2)
          if match.game == 8 {
            Label("Wii  •  Models can aim Slowgo (1–5)", systemImage: "gamecontroller.fill")
              .font(roundFont(14)).foregroundStyle(Color.ink)
          } else {
            HStack {
              Label("Thought bubbles", systemImage: "bubble.left.fill").font(roundFont(14))
              Spacer()
              Picker("", selection: $match.mode) {
                Text("Off").tag("off")
                Text("Move").tag("move")
                Text("Move + reason").tag("details")
              }.labelsHidden().fixedSize()
            }
          }
          HStack {
            Label("Player thoughts in sidebar", systemImage: "sidebar.right").font(roundFont(14))
            Spacer()
            Toggle("", isOn: $match.sidebar).labelsHidden().toggleStyle(.switch).controlSize(.small)
          }.help(
            match.game == 8
              ? "Show moves, reasons and private plans. Plans stay out of recordings and other players’ prompts."
              : "Show each model’s latest public move and reason. Native CPUs provide no commentary."
          ).padding(.top, 4)
          HStack {
            Label("API calls per player", systemImage: "number.circle.fill").font(roundFont(14))
            Spacer()
            Button("\(match.limit)") { showLimit.toggle() }.popover(isPresented: $showLimit) {
              VStack(alignment: .leading, spacing: 15) {
                Text("Request limit per API player").font(roundFont(16))
                Slider(
                  value: Binding(get: { Double(match.limit) }, set: { match.limit = Int($0) }),
                  in: 1...10000, step: 1)
                HStack {
                  ForEach([1000, 2000, 5000, 7500], id: \.self) { n in
                    Button("\(n)") { match.limit = n }
                  }
                }
                Stepper("\(match.limit) requests per match", value: $match.limit, in: 1...10000)
                Text(
                  "Each player has a separate limit. Failed requests and up to five automatic retries per move count toward it."
                )
                .foregroundStyle(.secondary)
              }.padding(18).frame(width: 300)
            }
            Stepper("", value: $match.limit, in: 1...10000).labelsHidden()
          }.padding(.top, 8).disabled(match.apiCount == 0).opacity(match.apiCount == 0 ? 0.48 : 1)
        }.padding(22).frame(width: 457, height: 450).card()
      }
      RecordStrip(match: match)
      HStack {
        VStack(alignment: .leading, spacing: 3) {
          Text("Mario Party \(match.game)  •  \(match.board.name)").font(roundFont(16, .heavy))
          Text(summary).font(roundFont(13, .semibold)).foregroundStyle(Color(rgb: 0xc4caef))
        }.foregroundStyle(.white)
        Spacer()
        if !match.resume.isEmpty {
          Button("New match") { match.resume = "" }.buttonStyle(.plain).foregroundStyle(.white)
        }
        Button {
          if match.isMetered { confirm = true } else { match.start() }
        } label: {
          Label(
            !match.resume.isEmpty
              ? "Load paused"
              : match.isTest
                ? (match.record == .off ? "Start test" : "Record test")
                : match.seats.contains(where: { $0.kind == .open })
                  ? "Create room" : match.record == .off ? "Start watching" : "Start recording",
            systemImage: "play.fill")
        }.buttonStyle(PressStyle()).keyboardShortcut(.defaultAction)
      }
    }.frame(width: 884).foregroundStyle(Color.ink)
      .alert(
        match.isTest ? "Start a metered 2-turn test?" : "Start a metered match?",
        isPresented: $confirm
      ) {
        Button("Cancel", role: .cancel) {}
        Button(match.isTest ? "Start test" : "Start match") { match.start() }
      } message: {
        Text(
          (match.isTest
            ? "Play stops after two rounds. Each turn can take multiple requests. " : "")
            + (match.game == 8
              ? "Each API player has a limit of \(match.limit) paid calls. Models choose investments, routes, purchases, Candy use, discards and Slowgo numbers. Failed requests wait for a manual retry."
              : "OpenAI API players (\(match.apiCount)) can use up to \(match.limit) paid requests each, including up to five retries per failed move. Codex threads (\(match.codexCount)) consume Codex usage when they wake. Play begins when all seats are filled.")
        )
      }
  }
  var summary: String {
    if match.resume.contains("/turns/"), let number = Int(match.resume.suffix(2)) {
      return "End of turn \(number)  •  New branch  •  Opens paused"
    }
    if !match.resume.isEmpty { return "Resume from autosave  •  Opens paused" }
    if match.game == 8 {
      if match.seats.contains(where: { $0.kind == .open || $0.kind == .codex }) {
        return "Switch open seats and Codex threads to API or CPU."
      }
      return "\(match.turns) rounds  •  \(match.apiCount) API players  •  CPU darts and minigames"
    }
    if match.isTest {
      if match.record.contains(.share) && match.seats.allSatisfy({ $0.kind == .cpu }) {
        return "Two rounds  •  CPUs have no lines to narrate  •  No API calls"
      }
      let usage =
        match.isMetered
        ? "Usage applies"
        : match.seats.contains(where: { $0.kind == .open })
          ? "Invite players after starting" : "No API calls"
      return "Stops after two rounds, including minigames  •  \(usage)"
    }
    if match.isMetered {
      return
        "\(match.apiCount) API players  •  \(match.codexCount) automatic Codex threads  •  Usage applies"
    }
    if match.seats.contains(where: { $0.kind == .open }) {
      return "Share the invitation after creating the room."
    }
    if match.record.contains(.share) {
      return "CPU players have no lines to narrate  •  No API calls"
    }
    return "Four native CPUs  •  No API calls"
  }
}
