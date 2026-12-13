import Darwin
import SwiftUI

struct Watch: View {
  @ObservedObject var match: Match
  let state: Status
  @State private var copied = ""
  @State private var end = false
  @State private var showLimit = false
  @State private var showHotels = false
  @State private var proposedLimit = 0
  func copy(_ message: String, _ label: String) {
    let p = NSPasteboard.general
    p.clearContents()
    p.setString(message, forType: .string)
    copied = label
    DispatchQueue.main.asyncAfter(deadline: .now() + 2) { if copied == label { copied = "" } }
  }
  func player(_ i: Int) -> some View {
    let name = names[i]
    let seat = state.player(name)
    let score = state.scores.first { $0.port == i + 1 }
    return VStack(alignment: .leading, spacing: 2) {
      HStack(spacing: 10) {
        Badge(i: i).scaleEffect(0.86)
        VStack(alignment: .leading, spacing: 3) {
          HStack {
            Text(name).font(roundFont(16, .heavy))
            if state.active == name {
              Image(systemName: "play.fill").font(.caption2).foregroundStyle(Color.ink)
            }
            Spacer()
            if let s = score, seat != nil,
              !(match.game == 8 && ["Final results", "Results ready"].contains(state.activity))
            {
              HStack(spacing: 3) {
                Image(systemName: "star.fill").foregroundStyle(Color(rgb: 0xe69b00))
                Text("\(s.stars)")
                Image(systemName: "circle.inset.filled").foregroundStyle(Color(rgb: 0xf49c18))
                  .padding(.leading, 5)
                Text("\(s.coins)")
              }.font(roundFont(13)).monospacedDigit()
            }
          }
          if let seat {
            let detail =
              seat.mode == "api"
              ? "API  \(state.attempts[name] ?? seat.calls)/\(state.apiCallLimitPerSeat)"
              : seat.mode.uppercased()
            Text("\(score?.character ?? "Joining")  •  \(detail)").font(roundFont(12, .semibold))
              .foregroundStyle(Color.soft)
          } else {
            HStack {
              Button(copied == name ? "Copied" : "Copy invite") {
                copy(
                  "Join the mario-party room \(state.code) as \(name) on this Mac. Use printenv CODEX_THREAD_ID to get this dedicated chat’s UUID and pass it as thread_id to join_room for automatic wake-ups. Keep the ticket private and end the registration turn. Play to win when woken. Publish a short move and public reason with show_move. Stop on room.yourTurn=false.",
                  name)
              }
              Button("Use CPU") { match.send("cpu", name) }
            }.controlSize(.small)
          }
        }
      }.frame(height: match.sidebar ? 46 : 56)
      if match.sidebar, let seat, seat.mode != "cpu" {
        if let t = state.thoughts[name] {
          VStack(alignment: .leading, spacing: 2) {
            HStack(alignment: .firstTextBaseline, spacing: 4) {
              Text(t.move).font(roundFont(13, .heavy))
              Spacer(minLength: 0)
              if t.turn > 0 { Text("T\(t.turn)").font(roundFont(10)).foregroundStyle(Color.soft) }
            }
            if !t.reason.isEmpty {
              Text(t.reason).font(roundFont(12, .medium)).foregroundStyle(Color.soft)
            }
            if match.game == 8, let plan = t.plan, !plan.isEmpty {
              HStack(alignment: .firstTextBaseline, spacing: 5) {
                Image(systemName: "lock.fill").font(.system(size: 10))
                Text("**Plan**  \(plan)")
                  .font(roundFont(12, .medium))
              }
              .foregroundStyle(Color.ink).padding(6)
              .frame(maxWidth: .infinity, alignment: .leading)
              .background(colors[i].opacity(0.10), in: RoundedRectangle(cornerRadius: 7))
              .help("Only this player and you see this plan. It stays out of the recordings.")
            }
          }.fixedSize(horizontal: false, vertical: true).padding(.leading, 9).overlay(
            alignment: .leading
          ) {
            Capsule().fill(colors[i]).frame(width: 3)
          }.padding(.horizontal, 4).padding(.bottom, 5)
        } else {
          Text(
            seat.error != nil
              ? "Waiting for your choice"
              : state.active == name && (match.game != 8 || state.choosing == true)
                ? "Planning a move…" : "No move shared yet"
          ).font(
            roundFont(12, .medium)
          ).foregroundStyle(Color.soft).padding(.leading, 6).padding(.bottom, 6)
        }
      }
    }.padding(.horizontal, 8).padding(.vertical, 4)
      .background(
        state.active == name ? Color.gold.opacity(0.38) : Color.white,
        in: RoundedRectangle(cornerRadius: 13))
  }
  var body: some View {
    VStack(spacing: 16) {
      HStack {
        Image(systemName: "die.face.5.fill").font(.title).foregroundStyle(Color.coral)
          .rotationEffect(.degrees(-10))
        VStack(alignment: .leading) {
          Text(match.board.name).font(roundFont(20, .heavy)).foregroundStyle(.white)
          Text(
            "Mario Party \(match.game)  •  \(match.isTest ? "Test round" : "Turn") \(state.turn) of \(state.total)"
          ).font(
            roundFont(13)
          ).foregroundStyle(Color(rgb: 0xced8ff))
        }
        Spacer()
        if let path = match.output {
          Button {
            NSWorkspace.shared.open(path)
          } label: {
            HStack(spacing: 7) {
              Circle().fill(state.blocked ? Color.orange : Color.coral).frame(width: 9, height: 9)
              Text(
                state.blocked
                  ? "Stopped"
                  : String(
                    format: "REC  %02d:%02d", state.captured / 1800, (state.captured / 30) % 60)
              ).monospacedDigit()
              Image(systemName: "folder")
            }.font(roundFont(13)).padding(.horizontal, 12).frame(height: 34).background(
              .white.opacity(0.1), in: Capsule())
          }.foregroundStyle(.white).buttonStyle(.plain).help("Show recordings in Finder")
        }
        if !state.testComplete && state.activity != "Results ready" {
          Button {
            match.send(state.paused ? "resume" : "pause")
          } label: {
            Label(
              state.paused ? "Resume" : "Pause",
              systemImage: state.paused ? "play.fill" : "pause.fill")
          }.buttonStyle(PressStyle()).keyboardShortcut(.space, modifiers: [])
        }
        Button("Save & end") {
          if state.testComplete { match.stop() } else { end = true }
        }.buttonStyle(PressStyle(fill: .white)).padding(
          .leading, 6)
      }
      if state.testComplete && !state.blocked {
        Label(
          "Both rounds are complete. Choose Save & end to return to setup.",
          systemImage: "checkmark.circle.fill"
        )
        .font(roundFont(14)).padding(12).frame(maxWidth: .infinity)
        .background(Color.gold, in: RoundedRectangle(cornerRadius: 12))
      } else if state.blocked {
        HStack {
          Image(systemName: "exclamationmark.triangle.fill")
          Text(state.notice + "   New model calls are paused.").font(roundFont(14))
          Spacer()
        }.padding(12).background(Color.gold, in: RoundedRectangle(cornerRadius: 12))
      }
      HStack(spacing: 16) {
        Group {
          let screen = GameFrame(path: state.path).frame(maxWidth: .infinity, maxHeight: .infinity)
          if match.game == 8 {
            screen.aspectRatio(4.0 / 3.0, contentMode: .fit)
          } else {
            screen
          }
        }
        .background(.black).clipShape(RoundedRectangle(cornerRadius: 16))
        .overlay(RoundedRectangle(cornerRadius: 16).stroke(Color.ink, lineWidth: 2))
        VStack(alignment: .leading, spacing: 9) {
          HStack {
            Circle().fill(state.paused || state.issue != nil ? .orange : .green).frame(
              width: 10, height: 10)
            Text(state.headline).font(roundFont(18, .heavy)).lineLimit(1).minimumScaleFactor(0.7)
          }
          ScrollView {
            VStack(alignment: .leading, spacing: 4) {
              ForEach(0..<4, id: \.self) { i in player(i) }
              if let a = state.active, let player = state.player(a),
                player.retry > 0 && !state.paused
              {
                Text(
                  player.retryReason
                    + (player.retrySeconds > 0
                      ? " Retrying in \(player.retrySeconds)s." : " Retrying…")
                )
                .font(roundFont(13)).foregroundStyle(Color.ink)
                .padding(9).frame(maxWidth: .infinity, alignment: .leading)
                .background(Color.gold.opacity(0.26), in: RoundedRectangle(cornerRadius: 10))
              }
              if let issue = state.issue, !state.blocked {
                Text(issue).font(roundFont(13)).foregroundStyle(.red).fixedSize(
                  horizontal: false, vertical: true)
                if let active = state.active, let p = state.player(active),
                  p.error != nil && p.mode != "cpu"
                {
                  HStack {
                    Button("Retry") { match.send("retry", state.retryID ?? "") }.help(
                      "Retry may use additional paid requests.")
                    if match.game != 8 { Button("Use CPU") { match.send("cpu", active) } }
                  }
                }
              }
              if !state.waitingFor.isEmpty {
                Text("Invite each open seat in a separate chat on this Mac.").font(
                  roundFont(13, .medium)
                ).foregroundStyle(Color.soft).padding(.top, 6)
              }
            }
          }
          Divider()
          if match.apiCount > 0 && !state.testComplete {
            HStack {
              Text("Limit per player").font(roundFont(12))
              Spacer()
              Button {
                proposedLimit = min(state.apiCallLimitPerSeat + 500, 10000)
                showLimit = true
              } label: {
                Label(
                  state.apiCallLimitPerSeat == 10000 ? "At maximum" : "Raise limit",
                  systemImage: "plus.circle.fill")
              }.font(roundFont(12)).disabled(state.apiCallLimitPerSeat >= 10000)
                .popover(isPresented: $showLimit) {
                  VStack(alignment: .leading, spacing: 12) {
                    Text("Raise the API limit").font(roundFont(17, .heavy))
                    Text(
                      "Currently \(state.apiCallLimitPerSeat) requests per player. Paid attempts across all branches count, including retries."
                    )
                    .font(roundFont(13, .medium)).fixedSize(horizontal: false, vertical: true)
                    HStack {
                      ForEach([100, 500, 1000], id: \.self) { n in
                        Button("+\(n)") {
                          proposedLimit = min(10000, state.apiCallLimitPerSeat + n)
                        }
                      }
                    }
                    Stepper(
                      "\(proposedLimit) per player", value: $proposedLimit,
                      in: min(10000, state.apiCallLimitPerSeat + 1)...10000)
                    Text(
                      "A player waiting at the limit can then continue. Paused games stay paused."
                    ).font(roundFont(12, .medium)).fixedSize(horizontal: false, vertical: true)
                    HStack {
                      Button("Cancel") { showLimit = false }
                      Spacer()
                      Button("Raise to \(proposedLimit)") {
                        match.send("limit", String(proposedLimit))
                        showLimit = false
                      }.buttonStyle(.borderedProminent).disabled(
                        proposedLimit <= state.apiCallLimitPerSeat)
                    }
                  }.padding(18).frame(width: 310)
                }
            }
          }
          Label(
            state.testComplete
              ? "Both rounds finished"
              : state.completedTurn > 0
                ? "Saved through turn \(state.completedTurn)"
                : state.saved > 0 ? "Autosave ready" : "Waiting for board save",
            systemImage: "checkmark.circle.fill"
          ).font(
            roundFont(11)
          ).foregroundStyle(Color.soft)
          HStack {
            Text("Player thoughts").font(roundFont(13))
            Spacer()
            Toggle("Player thoughts", isOn: $match.sidebar).labelsHidden().toggleStyle(.switch)
              .controlSize(.small)
          }
          .help(
            match.game == 8
              ? "Show each move, reason and private plan. Plans appear only in the live sidebar."
              : "Show each model’s latest public move and reason. Native CPUs provide no commentary.")
          if match.game != 8 {
            HStack {
              Text("Bubbles").font(roundFont(13))
              Spacer()
              Picker(
                "",
                selection: Binding(
                  get: { match.mode },
                  set: {
                    match.mode = $0
                    match.send("mode", $0)
                  })
              ) {
                Text("Off").tag("off")
                Text("Move").tag("move")
                Text("Move + reason").tag("details")
              }.labelsHidden().fixedSize()
            }
            HStack {
              Button {
                copy(state.code, "Room")
              } label: {
                Label(copied == "Room" ? "Copied" : "Copy room code", systemImage: "doc.on.doc")
              }.buttonStyle(.plain).font(roundFont(12))
              Spacer()
              if state.activity == "Final results" && !state.paused {
                Button("Tap A") { match.send("tap") }.help("Advance the awards")
              } else if let active = state.active,
                state.player(active)?.mode == "cpu" && !state.paused
              {
                Button("Tap A") { match.send("tap") }.help("Advance a stalled CPU prompt")
              }
            }.frame(height: 25)
          } else {
            Button {
              showHotels.toggle()
            } label: {
              HStack {
                Label("Hotels", systemImage: "building.2.fill")
                Spacer()
                Text("\(state.dkBowser ?? "…") spaces")
                Image(systemName: "chevron.right").font(.caption)
              }.font(roundFont(13)).padding(9).foregroundStyle(Color.ink)
                .background(Color.gold.opacity(0.32), in: RoundedRectangle(cornerRadius: 10))
            }.buttonStyle(.plain).popover(isPresented: $showHotels, arrowEdge: .leading) {
              HotelTable(state: state)
            }
            Label("Darts and minigames on CPU", systemImage: "gamecontroller.fill")
              .font(roundFont(12))
          }
        }.padding(15).frame(width: match.sidebar ? 292 : 264).card()
      }
    }.foregroundStyle(Color.ink).padding(22)
      .disabled(match.ending)
      .overlay {
        if match.ending {
          HStack {
            ProgressView().controlSize(.small)
            Text("Finishing the match…").font(roundFont(15))
          }
          .padding(22).background(.regularMaterial, in: RoundedRectangle(cornerRadius: 18))
        }
      }
      .alert("End this match?", isPresented: $end) {
        Button("Cancel", role: .cancel) {}
        Button("End match", role: .destructive) { match.stop() }
      } message: {
        Text(
          "The recording will finish and the room will close. Use Resume to restore the latest board autosave."
        )
      }
  }
}

final class Delegate: NSObject, NSApplicationDelegate, NSWindowDelegate {
  var match: Match?
  func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
  func confirm() -> Bool {
    guard let match, match.running, match.input != nil else { return true }
    let alert = NSAlert()
    alert.messageText = "End the match and quit?"
    alert.informativeText =
      match.status?.testComplete == true
      ? "This test has finished. To export narration, keep watching and choose Save & end."
      : "The room will close. Resume from the last board autosave when you reopen the app."
    alert.addButton(withTitle: "Keep watching")
    alert.addButton(withTitle: "End match")
    if alert.runModal() == .alertSecondButtonReturn {
      match.stop()
      self.match = nil
      return true
    }
    return false
  }
  func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
    confirm() ? .terminateNow : .terminateCancel
  }
}
@main
struct PartyWatch: App {
  @NSApplicationDelegateAdaptor(Delegate.self) var delegate
  @StateObject var match = Match()
  var body: some Scene {
    Window("Party Watch", id: "main") {
      ZStack {
        StudioBackground()
        if let s = match.status {
          Watch(match: match, state: s)
        } else if match.running {
          VStack(spacing: 22) {
            ProgressView()
            Text("Opening \(match.board.name)…").font(roundFont(20, .heavy)).foregroundStyle(.white)
            Button("Cancel") { match.stop() }
          }
        } else {
          Setup(match: match)
        }
      }.frame(minWidth: 940, minHeight: 688).preferredColorScheme(.light)
        .onAppear {
          signal(SIGPIPE, SIG_IGN)
          delegate.match = match
          NSApp.activate(ignoringOtherApps: true)
          #if UI_TEST
            Preview.run(match)
          #endif
        }
        .onDisappear { if match.running { match.stop() } }
        .sheet(isPresented: $match.voiceoverShown) { VoiceoverSheet(match: match) }
        .alert(
          "Party Watch",
          isPresented: Binding(get: { match.error != nil }, set: { if !$0 { match.error = nil } })
        ) {
          Button("OK") { match.error = nil }
        } message: {
          Text(match.error ?? "")
        }
    }.defaultSize(width: 984, height: 730).windowResizability(.contentMinSize)
  }
}
