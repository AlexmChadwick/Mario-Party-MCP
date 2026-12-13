import SwiftUI

struct VoiceoverSheet: View {
  @ObservedObject var match: Match
  @Environment(\.dismiss) private var dismiss
  @State private var folder: URL?
  @State private var result: URL?
  @State private var message = ""
  @State private var busy = false
  @AppStorage("voiceoverModelLabels") private var models = false
  private static let voices = ["Samantha", "Daniel", "Karen", "Moira"]
  private static let openAIVoices = ["marin", "cedar", "ash", "coral"]
  @State private var selected = Self.voices
  @State private var onlineVoices = Self.openAIVoices
  @State private var cloud = false
  @State private var confirm = false
  @State private var captionCount = 0

  var estimate: String {
    String(
      format: "%d lines  •  About $%.2f before cache savings", captionCount,
      Double(captionCount) * 0.00236)
  }

  func countCaptions() {
    guard let path = folder?.appendingPathComponent("Moves.jsonl"),
      let contents = try? String(contentsOf: path, encoding: .utf8)
    else {
      captionCount = 0
      return
    }
    captionCount = contents.split(separator: "\n").count
  }

  func choose() {
    let panel = NSOpenPanel()
    panel.canChooseDirectories = true
    panel.canChooseFiles = false
    panel.allowsMultipleSelection = false
    panel.prompt = "Use recording"
    panel.directoryURL = folder?.deletingLastPathComponent() ?? URL(fileURLWithPath: match.folder)
    if panel.runModal() == .OK {
      folder = panel.url
      countCaptions()
      message = ""
      result = nil
    }
  }

  func export() {
    guard let folder, !busy else { return }
    result = nil
    let p = Process()
    let pipe = Pipe()
    p.executableURL = project.appendingPathComponent(".venv/bin/python")
    p.currentDirectoryURL = project
    p.arguments =
      ["-m", "party.voiceover", folder.path] + (models ? ["--models"] : [])
      + (cloud ? ["--openai"] : []) + ["--voices"]
      + (cloud ? onlineVoices : selected)
    p.environment = [
      "PATH": "/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin",
      "HOME": NSHomeDirectory(), "LANG": "en_US.UTF-8", "TMPDIR": NSTemporaryDirectory(),
    ]
    let input = Pipe()
    if cloud { p.standardInput = input } else { p.standardInput = FileHandle.nullDevice }
    p.standardOutput = pipe
    p.standardError = FileHandle.nullDevice
    do {
      let key = cloud ? try match.vault.read() : ""
      try p.run()
      if cloud {
        defer { try? input.fileHandleForWriting.close() }
        try input.fileHandleForWriting.write(contentsOf: Data((key + "\n").utf8))
      }
    } catch let error as SharedKeyError {
      message = error.localizedDescription
      return
    } catch {
      message = "Couldn’t start the exporter. Check the project folder."
      return
    }
    message = "Reading saved moves…"
    busy = true
    DispatchQueue.global(qos: .userInitiated).async {
      var data = Data()
      var last = ""
      while true {
        let bytes = pipe.fileHandleForReading.availableData
        if bytes.isEmpty { break }
        data.append(bytes)
        while let end = data.firstIndex(of: 10) {
          let line = String(decoding: data[..<end], as: UTF8.self)
          data.removeSubrange(...end)
          last = line
          DispatchQueue.main.async { message = line }
        }
      }
      p.waitUntilExit()
      let line = last
      DispatchQueue.main.async {
        busy = false
        if p.terminationStatus == 0 && FileManager.default.fileExists(atPath: line) {
          result = URL(fileURLWithPath: line)
          message = "Narrated MP4 saved beside your recording."
        } else if line.isEmpty || line.hasPrefix("Voicing") || line.hasPrefix("Finalizing") {
          message = "Export interrupted. Keep the original files and try again."
        }
      }
    }
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 11) {
      HStack {
        Image(systemName: "waveform").frame(width: 42, height: 42).background(
          Color.gold, in: Circle())
        Text("Voiceover").font(roundFont(24, .heavy))
        Spacer()
        Text("4:3   •   MP4").font(roundFont(13)).foregroundStyle(Color.soft)
      }
      Picker("Voices", selection: $cloud) {
        Text("Mac  •  Free").tag(false)
        Text("OpenAI  •  Paid").tag(true)
      }.pickerStyle(.segmented).onChange(of: cloud) {
        message = ""
        result = nil
      }
      Text(
        cloud
          ? "Create an extra MP4 with AI voices using your shared key. Only published lines go to OpenAI. Completed lines are cached for reuse."
          : "Narrated uses Mac voices after Save & end. Select OpenAI here to create an additional movie from the same recording."
      )
      .fixedSize(horizontal: false, vertical: true).foregroundStyle(Color.soft)
      HStack {
        Image(systemName: "folder.fill")
        Text(folder?.lastPathComponent ?? "Select a finished recording").lineLimit(1)
          .truncationMode(.middle)
        Spacer()
        Button("Choose folder…") { choose() }
      }
      if cloud {
        Text(
          !match.hasSharedKey
            ? "Save a key in Shared key first."
            : captionCount == 0
              ? "Choose a Sidebar or Narrated recording with published lines." : estimate
        )
        .font(roundFont(13)).foregroundStyle(Color.soft)
      }
      Picker("Speaker label", selection: $models) {
        Text("Player name").tag(false)
        Text("Model ID").tag(true)
      }.pickerStyle(.segmented)
      if models {
        Text("Shows the model ID when available. Otherwise the player name is used.").font(
          roundFont(12, .medium)
        ).foregroundStyle(Color.soft)
      }
      ForEach(0..<4, id: \.self) { i in
        HStack(spacing: 10) {
          Badge(i: i).scaleEffect(0.82)
          Text(names[i]).font(roundFont(16, .heavy))
          Spacer()
          Picker(
            names[i],
            selection: Binding(
              get: { cloud ? onlineVoices[i] : selected[i] },
              set: { voice in
                if cloud {
                  if let other = onlineVoices.firstIndex(of: voice) {
                    onlineVoices.swapAt(i, other)
                  }
                } else if let other = selected.firstIndex(of: voice) {
                  selected.swapAt(i, other)
                }
              })
          ) {
            ForEach(cloud ? Self.openAIVoices : Self.voices, id: \.self) { voice in
              Text(voice.capitalized).tag(voice)
            }
          }.labelsHidden().frame(width: 165)
        }.frame(height: 32)
      }
      Text("Choosing another player’s voice swaps the two.").font(roundFont(12, .medium))
        .foregroundStyle(Color.soft)
      Divider()
      if !message.isEmpty {
        HStack {
          if busy { ProgressView().controlSize(.small) }
          Text(message).fixedSize(horizontal: false, vertical: true)
        }
      }
      HStack {
        Button("Close") { dismiss() }.keyboardShortcut(.cancelAction)
        Spacer()
        if let result {
          Button("Show in Finder") { NSWorkspace.shared.activateFileViewerSelecting([result]) }
        }
        Button(cloud ? "Create OpenAI video…" : "Create video") {
          if cloud {
            countCaptions()
            confirm = true
          } else {
            export()
          }
        }.disabled(folder == nil || (cloud && (!match.hasSharedKey || captionCount == 0)))
          .keyboardShortcut(.defaultAction)
      }
    }.disabled(busy).interactiveDismissDisabled(busy)
      .alert("Create a paid OpenAI voiceover?", isPresented: $confirm) {
        Button("Cancel", role: .cancel) {}
        Button("Create video") { export() }
      } message: {
        Text(
          "\(estimate). Actual cost depends on token usage. Voice charges are separate from player request limits. Your original videos stay intact."
        )
      }
      .onAppear {
        if let saved = match.preferences.stringArray(forKey: "voiceoverVoices"), saved.count == 4,
          Set(saved) == Set(Self.voices)
        {
          selected = saved
        }
        folder = match.pendingNarration ?? match.lastOutput
        countCaptions()
        if let saved = match.preferences.stringArray(forKey: "openAIVoices"), saved.count == 4,
          Set(saved) == Set(Self.openAIVoices)
        {
          onlineVoices = saved
        }
        if match.pendingNarration != nil {
          match.pendingNarration = nil
          export()
        }
      }
      .onChange(of: selected) { match.preferences.set(selected, forKey: "voiceoverVoices") }
      .onChange(of: onlineVoices) { match.preferences.set(onlineVoices, forKey: "openAIVoices") }
      .font(roundFont(14, .medium)).controlSize(.large).foregroundStyle(Color.ink)
      .padding(26).frame(width: 510)
  }
}
