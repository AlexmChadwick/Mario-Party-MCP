#if UI_TEST
  import SwiftUI
  @MainActor
  enum Preview {
    static var gameRects = [Int: CGRect]()
    static func click(_ g: Int, edge: Bool = false) async {
      guard let w = NSApp.windows.first(where: { $0.title == "Party Watch" }) ?? NSApp.keyWindow,
        let v = w.contentView, let rect = gameRects[g]
      else {
        print("Missing button")
        exit(20)
      }
      let point = NSPoint(x: edge ? rect.minX + 9 : rect.midX, y: v.bounds.height - rect.midY)
      print("Click", g, point)
      for type in [NSEvent.EventType.leftMouseDown, .leftMouseUp] {
        let e = NSEvent.mouseEvent(
          with: type, location: point, modifierFlags: [],
          timestamp: ProcessInfo.processInfo.systemUptime, windowNumber: w.windowNumber,
          context: nil, eventNumber: 0, clickCount: 1, pressure: 1)!
        NSApp.postEvent(e, atStart: false)
      }
      try? await Task.sleep(nanoseconds: 350_000_000)
    }

    static func liveLimit(_ m: Match) async {
      // No request can dispatch with three vacant seats.
      m.seats =
        [Seat(kind: .api, model: "offline-test", key: "offline-test")]
        + [Seat](repeating: Seat(kind: .open), count: 3)
      m.start()
      for _ in 0..<120 {
        if m.status != nil || m.error != nil { break }
        try? await Task.sleep(nanoseconds: 200_000_000)
      }
      guard let state = m.status, state.waitingFor.count == 3, m.limit == 2000 else { exit(57) }
      m.send("pause")
      m.send("limit", "2500")
      for _ in 0..<50 {
        if m.limit == 2500 { break }
        try? await Task.sleep(nanoseconds: 100_000_000)
      }
      guard let second = m.status, second.paused, second.frame == state.frame,
        m.limit == 2500, second.attempts["Astra"] == 0
      else { exit(58) }
      snap("live-budget")
      m.stop()
      for _ in 0..<100 {
        if !m.running { break }
        try? await Task.sleep(nanoseconds: 100_000_000)
      }
      guard let saved = Save.all().first(where: { $0.id == state.code }), saved.limit == 2500 else {
        exit(59)
      }
      m.load(saved)
      guard m.seats[0].model == "offline-test" && m.limit == 2500 else { exit(60) }
      print("In-game budget, paused state, zero calls and restored limit passed.")
    }
    static func navigation(_ m: Match) async {
      guard m.limit == 2000 else { exit(53) }
      m.seats = [Seat](repeating: Seat(kind: .open), count: 4)
      for turns in [2, 35, 50, 20, 2] {
        await click(30 + turns)
        guard m.turns == turns else {
          snap("failed-turn")
          print("Turn selection failed", turns, m.turns)
          exit(51)
        }
      }
      for g in [1, 2, 3, 8] {
        if g == 8 { m.seats = [Seat](repeating: Seat(), count: 4) }
        await click(g)
        guard m.game == g && m.index == 0 else { exit(Int32(20 + g)) }
        snap("game-\(g)")
        m.start()
        for _ in 0..<250 {
          if m.status != nil || m.error != nil { break }
          try? await Task.sleep(nanoseconds: 200_000_000)
        }
        guard let state = m.status, state.selectedGame == g, state.total == 2, !state.testComplete,
          state.selectedBoard == boards[g - 1][0].name
        else {
          print("Wrong board or startup failed", m.error ?? "")
          exit(25)
        }
        print("Verified emulator", g, state.selectedBoard)
        if g == 8 {
          guard state.dkBowser == "DK", let ledger = state.hotels, ledger.count == 7,
            ledger.map(\.space) == [38, 6, 13, 33, 56, 268, 258],
            ledger.allSatisfy({ Set($0.invested.keys) == Set(names) && $0.total == 0 })
          else { exit(61) }
          try? await Task.sleep(nanoseconds: 700_000_000)
          snap("watch-8")
          let table = NSHostingView(rootView: HotelTable(state: state))
          table.frame.size = table.fittingSize
          guard let rep = table.bitmapImageRepForCachingDisplay(in: table.bounds) else { exit(62) }
          table.cacheDisplay(in: table.bounds, to: rep)
          try? rep.representation(using: .png, properties: [:])?.write(
            to: project.appendingPathComponent(".local/hotels-ui.png"))
        }
        m.stop()
        for _ in 0..<100 {
          if !m.running { break }
          try? await Task.sleep(nanoseconds: 100_000_000)
        }
        guard !m.running else { exit(26) }
        try? await Task.sleep(nanoseconds: 400_000_000)
      }
      for g in [1, 2, 3] {
        if g == 2 { m.index = 7 }
        await click(g, edge: true)
        guard m.game == g && m.index == 0 else { exit(27) }
      }
      print("Button edge clicks and board reset passed.")
    }
    static func keys(_ phase: String, _ id: String) throws {
      guard UUID(uuidString: id) != nil else { exit(31) }
      let service = "local.PartyWatch.temporary-test." + id
      let vault = KeyStore(service: service)
      let defaults = UserDefaults(suiteName: service)!
      let match = Match(vault: vault, preferences: defaults)
      switch phase {
      case "create":
        guard try !vault.exists() else { exit(32) }
        try match.saveShared(key: "dummy-first", model: "test-model", useAll: true)
        match.seats[1].model = "custom"
        guard match.apiCount == 4 && match.isMetered else { exit(33) }
      case "replace":
        guard match.hasSharedKey, match.apiCount == 4, match.seats[1].model == "custom",
          match.seats[2].model == "test-model"
        else { exit(34) }
        guard try vault.read() == "dummy-first" else { exit(35) }
        try match.saveShared(key: "dummy-second", model: "next-model", useAll: true)
      case "verify":
        guard try vault.read() == "dummy-second", match.apiCount == 4,
          match.seats[0].model == "next-model", match.seats[1].model == "custom"
        else { exit(36) }
        let data = try match.launchData()
        guard let text = String(data: data, encoding: .utf8),
          text.components(separatedBy: "dummy-second").count == 2
        else { exit(37) }
        guard !String(describing: defaults.persistentDomain(forName: service)).contains("dummy-")
        else { exit(38) }
        try match.removeShared()
        guard match.apiCount == 0 else { exit(39) }
      case "removed":
        guard try !vault.exists(), !match.hasSharedKey, match.apiCount == 0 else { exit(40) }
        defaults.removePersistentDomain(forName: service)
      case "cleanup":
        try vault.remove()
        defaults.removePersistentDomain(forName: service)
      default: exit(41)
      }
      defaults.synchronize()
      print("Isolated Keychain test passed", phase)
    }

    static func snap(_ file: String) {
      guard
        let view = NSApp.windows.first(where: { $0.title == "Party Watch" })?.contentView
          ?? NSApp.keyWindow?.contentView,
        let rep = view.bitmapImageRepForCachingDisplay(in: view.bounds)
      else {
        print("No window")
        return
      }
      view.cacheDisplay(in: view.bounds, to: rep)
      try? rep.representation(using: .png, properties: [:])?.write(
        to: project.appendingPathComponent(".local/studio/\(file).png"))
    }
    static func recordTest(_ m: Match) async {
      await click(32)
      guard m.isTest else {
        snap("failed-record")
        exit(52)
      }
      m.record = .off
      try? await Task.sleep(nanoseconds: 500_000_000)
      for (button, expected) in [
        (11, 1), (12, 3), (11, 2), (14, 6), (11, 7), (12, 5), (11, 4), (14, 0), (17, 7), (17, 0),
        (17, 7),
      ] {
        await click(button)
        let data = try! JSONEncoder().encode(m.record)
        guard m.record.rawValue == expected,
          (try? JSONDecoder().decode(Recording.self, from: data)) == m.record
        else {
          print("Bad choice", expected, m.record.rawValue)
          exit(48)
        }
      }
      snap("all-outputs")
      print("All recording combinations, Clear and All three passed.")
      m.seats = [Seat](repeating: Seat(kind: .open), count: 4)
      m.record = .all
      m.start()
      for _ in 0..<100 {
        try? await Task.sleep(nanoseconds: 200_000_000)
        if m.status != nil || m.error != nil { break }
      }
      guard let code = m.status?.code, m.status?.total == 2 else { exit(4) }
      let helper = Process()
      helper.executableURL = project.appendingPathComponent(".venv/bin/python")
      helper.arguments = ["tests/studio_captions.py", code]
      helper.currentDirectoryURL = project
      try! helper.run()
      for _ in 0..<240 {
        try? await Task.sleep(nanoseconds: 250_000_000)
        if m.status?.thoughts.count == 4 { break }
      }
      guard m.status?.thoughts.count == 4, (m.status?.captured ?? 0) > 200 else { exit(5) }
      try? await Task.sleep(nanoseconds: 700_000_000)
      snap("thoughts")
      m.mode = "off"
      m.send("mode", "off")
      try? await Task.sleep(nanoseconds: 700_000_000)
      snap("sidebar")
      m.sidebar = false
      m.mode = "details"
      m.send("mode", "details")
      try? await Task.sleep(nanoseconds: 700_000_000)
      snap("bubble")
      m.stop()
      for _ in 0..<50 {
        if !m.running { break }
        try? await Task.sleep(nanoseconds: 200_000_000)
      }
      guard !m.running, m.error == nil else { exit(11) }
      print("Four public moves and separate sidebar and bubble controls passed.")

      guard m.voiceoverShown, let folder = m.lastOutput else { exit(49) }
      for _ in 0..<360 {
        let files = (try? FileManager.default.contentsOfDirectory(atPath: folder.path)) ?? []
        if files.contains("Clean.mp4") && files.contains("Commentary.mp4")
          && files.contains(where: { $0.contains("Narrated") && $0.hasSuffix(".mp4") })
        {
          print("All three saved", folder.path)
          return
        }
        try? await Task.sleep(nanoseconds: 250_000_000)
      }
      exit(50)
    }
    static func run(_ m: Match) {
      Task {
        let args = CommandLine.arguments
        if args.count == 4 && args[1] == "--keys" {
          do {
            try keys(args[2], args[3])
            exit(0)
          } catch {
            print("Keychain test failed", error)
            exit(42)
          }
        }
        try? await Task.sleep(nanoseconds: 1_000_000_000)
        if args.contains("--limit") {
          await liveLimit(m)
          exit(0)
        }
        if CommandLine.arguments.contains("--navigation") {
          await navigation(m)
          exit(0)
        }
        m.folder = project.appendingPathComponent(".local/studio").path
        if args.contains("--record") {
          await recordTest(m)
          exit(0)
        }
        m.record = .both
        try? await Task.sleep(nanoseconds: 500_000_000)
        snap("setup")
        m.seats[2] = Seat(kind: .open)
        m.record = .off
        m.start()
        for _ in 0..<100 {
          try? await Task.sleep(nanoseconds: 200_000_000)
          if m.status != nil || m.error != nil { break }
        }
        try? await Task.sleep(nanoseconds: 700_000_000)
        snap("lobby")
        guard let s = m.status, s.waitingFor == ["Terra"] else {
          print("Bad room", m.error ?? "---")
          exit(1)
        }
        m.send("cpu", "Terra")
        for _ in 0..<180 {
          try? await Task.sleep(nanoseconds: 250_000_000)
          if (m.status?.frame ?? 0) > 610 { break }
        }
        m.send("pause")
        try? await Task.sleep(nanoseconds: 900_000_000)
        snap("watch")
        guard let playing = m.status, playing.paused, playing.frame > 610, playing.scores.count == 4
        else {
          print("No play")
          exit(2)
        }
        m.stop()
        try? await Task.sleep(nanoseconds: 1_400_000_000)
        guard !m.running else { exit(3) }
        print("Setup, lobby, CPU substitute, game frames, scoreboard, pause and shutdown passed.")
        guard let save = Save.all().first(where: { $0.id == s.code }) else { exit(6) }
        m.load(save)
        guard m.resume == s.code, m.seats.allSatisfy({ $0.kind == .cpu }) else { exit(7) }
        m.start()
        for _ in 0..<100 {
          try? await Task.sleep(nanoseconds: 200_000_000)
          if m.status != nil || m.error != nil { break }
        }
        guard let restored = m.status, restored.paused, restored.frame == playing.frame else {
          exit(8)
        }
        m.send("resume")
        try? await Task.sleep(nanoseconds: 1_000_000_000)
        guard (m.status?.frame ?? 0) > restored.frame else { exit(9) }
        m.stop()
        for _ in 0..<50 {
          if !m.running { break }
          try? await Task.sleep(nanoseconds: 200_000_000)
        }
        guard !m.running else { exit(10) }
        print("Reopened the exact saved game frame, verified paused state and resumed.")

        await recordTest(m)
        exit(0)
      }
    }
  }
#endif
