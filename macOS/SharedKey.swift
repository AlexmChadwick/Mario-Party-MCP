import SwiftUI

extension Match {
  func saveShared(key: String, model: String, useAll: Bool) throws {
    let trimmed = key.trimmingCharacters(in: .whitespacesAndNewlines)
    if !trimmed.isEmpty {
      try vault.save(trimmed)
    } else if try !vault.exists() {
      throw SharedKeyError(status: errSecItemNotFound)
    }
    let before = defaultModel
    defaultModel = model.trimmingCharacters(in: .whitespacesAndNewlines)
    preferences.set(defaultModel, forKey: "sharedModel")
    hasSharedKey = true
    seats = seats.map { old in
      guard useAll || old.kind == .shared else { return old }
      let custom = old.kind == .shared && old.model != before && !old.model.isEmpty
      return Seat(kind: .shared, model: custom ? old.model : defaultModel)
    }
  }

  func removeShared() throws {
    try vault.remove()
    hasSharedKey = false
    defaultModel = ""
    preferences.removeObject(forKey: "sharedModel")
    seats = seats.map { $0.kind == .shared ? Seat() : $0 }
  }

  func launchData() throws -> Data {
    let key = seats.contains(where: { $0.kind == .shared }) ? try vault.read() : nil
    return try JSONEncoder().encode(
      Launch(
        game: game, index: index, limit: limit, turns: turns, mode: mode,
        seats: seats.map(\.request), record: record, folder: folder, resume: resume, sharedKey: key)
    )
  }
}

struct SharedKeySheet: View {
  @ObservedObject var match: Match
  var player: Int? = nil
  @Environment(\.dismiss) var dismiss
  @State private var key = ""
  @State private var model = ""
  @State private var useAll = true
  @State private var confirm = false
  @State private var failure = ""
  var body: some View {
    VStack(alignment: .leading, spacing: 16) {
      HStack {
        Image(systemName: "key.fill").foregroundStyle(Color.ink).frame(width: 42, height: 42)
          .background(Color.gold, in: Circle())
        Text("Shared OpenAI key").font(roundFont(23, .heavy))
        Spacer()
        if match.hasSharedKey {
          Label("Saved", systemImage: "checkmark.circle.fill").foregroundStyle(.green)
        }
      }
      Text(
        "Save one key in this Mac’s Keychain. All shared players use the same billing account. Their conversations and strategies stay separate."
      )
      .fixedSize(horizontal: false, vertical: true)
      SecureField(
        match.hasSharedKey ? "Replacement key (leave blank to keep current key)" : "OpenAI API key",
        text: $key)
      TextField("Default OpenAI model ID (e.g. gpt-6-luna)", text: $model)
      Toggle("Use for Astra, Sol, Terra and Luna", isOn: $useAll)
      Text(
        "Shared players and their model IDs are remembered on this Mac. All API players use the same instructions. Use each player’s sliders to choose a different model. Saving starts no game and makes no API calls."
      )
      .font(roundFont(13, .medium)).foregroundStyle(Color.soft).fixedSize(
        horizontal: false, vertical: true)
      if !failure.isEmpty {
        Text(failure).foregroundStyle(.red).fixedSize(horizontal: false, vertical: true)
      }
      Divider()
      HStack {
        if match.hasSharedKey {
          Button("Forget key", role: .destructive) { confirm = true }
        }
        Spacer()
        Button("Cancel") { dismiss() }.keyboardShortcut(.cancelAction)
        Button(match.hasSharedKey ? "Save changes" : "Save in Keychain") {
          do {
            try match.saveShared(key: key, model: model, useAll: useAll)
            if let player, !useAll, match.seats[player].kind != .shared {
              match.seats[player] = Seat(kind: .shared, model: match.defaultModel)
            }
            key = ""
            dismiss()
          } catch { failure = error.localizedDescription }
        }.keyboardShortcut(.defaultAction)
          .disabled(
            !Seat.validModel(model)
              || (!match.hasSharedKey
                && key.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
          )
      }
    }
    .font(roundFont(14, .medium)).foregroundStyle(Color.ink).textFieldStyle(.roundedBorder)
    .controlSize(.large)
    .padding(26).frame(width: 495)
    .onAppear {
      model = match.defaultModel
      useAll =
        player == nil && (!match.hasSharedKey || match.seats.allSatisfy { $0.kind == .shared })
      do { match.hasSharedKey = try match.vault.exists() } catch {
        failure = error.localizedDescription
      }
    }.alert("Forget this Mac’s shared key?", isPresented: $confirm) {
      Button("Cancel", role: .cancel) {}
      Button("Forget key", role: .destructive) {
        do {
          try match.removeShared()
          dismiss()
        } catch { failure = error.localizedDescription }
      }
    } message: {
      Text(
        "This removes the saved key from Keychain and switches shared seats to CPU. The key stays valid at OpenAI."
      )
    }
  }
}
