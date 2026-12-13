import Foundation
import Security

struct SharedKeyError: LocalizedError {
  let status: OSStatus
  var errorDescription: String? {
    switch status {
    case errSecItemNotFound: return "Save a key in Shared key before starting this match."
    case errSecUserCanceled: return "Keychain access was canceled. No match started."
    case errSecInteractionNotAllowed, errSecAuthFailed:
      return "Unlock your login keychain and allow Party Watch to access its OpenAI key."
    default: return "Party Watch could not access its saved key (Keychain error \(status))."
    }
  }
}

struct KeyStore {
  let service: String
  static let shared = KeyStore(
    service: (Bundle.main.bundleIdentifier ?? "local.marioparty.PartyWatch") + ".OpenAI")
  private var query: [String: Any] {
    [
      kSecClass as String: kSecClassGenericPassword,
      kSecAttrService as String: service,
      kSecAttrAccount as String: "Shared OpenAI API key",
      kSecAttrSynchronizable as String: false,
    ]
  }
  func exists() throws -> Bool {
    var q = query
    q[kSecMatchLimit as String] = kSecMatchLimitOne
    let status = SecItemCopyMatching(q as CFDictionary, nil)
    if status == errSecItemNotFound { return false }
    guard status == errSecSuccess else { throw SharedKeyError(status: status) }
    return true
  }
  func read() throws -> String {
    var q = query
    q[kSecMatchLimit as String] = kSecMatchLimitOne
    q[kSecReturnData as String] = true
    var item: CFTypeRef?
    let status = SecItemCopyMatching(q as CFDictionary, &item)
    guard status == errSecSuccess else { throw SharedKeyError(status: status) }
    guard let data = item as? Data, let value = String(data: data, encoding: .utf8), !value.isEmpty
    else { throw SharedKeyError(status: errSecDecode) }
    return value
  }
  func save(_ value: String) throws {
    let key = value.trimmingCharacters(in: .whitespacesAndNewlines)
    guard !key.isEmpty, key.utf8.count <= 4096, key.utf8.allSatisfy({ $0 > 32 && $0 < 127 }) else {
      throw SharedKeyError(status: errSecParam)
    }
    let change = [kSecValueData as String: Data(key.utf8)]
    var status = SecItemUpdate(query as CFDictionary, change as CFDictionary)
    if status == errSecItemNotFound {
      var item = query
      item[kSecValueData as String] = Data(key.utf8)
      item[kSecAttrLabel as String] = "Party Watch • OpenAI"
      status = SecItemAdd(item as CFDictionary, nil)
    }
    guard status == errSecSuccess else { throw SharedKeyError(status: status) }
  }
  func remove() throws {
    let status = SecItemDelete(query as CFDictionary)
    guard status == errSecSuccess || status == errSecItemNotFound else {
      throw SharedKeyError(status: status)
    }
  }
}
