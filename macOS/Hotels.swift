import SwiftUI

struct HotelTable: View {
  let state: Status
  var body: some View {
    VStack(alignment: .leading, spacing: 13) {
      HStack {
        Text("Hotel investments").font(roundFont(21, .heavy))
        Spacer()
        Text("Turn \(state.turn)").font(roundFont(14)).foregroundStyle(Color.soft)
      }
      Grid(horizontalSpacing: 8, verticalSpacing: 8) {
        GridRow {
          Text("Hotel").gridColumnAlignment(.leading)
          Image(systemName: "star.fill").foregroundStyle(Color(rgb: 0xe69b00))
          ForEach(0..<4, id: \.self) { i in
            VStack(spacing: 4) {
              Image(systemName: symbols[i]).foregroundStyle(colors[i])
              Text(names[i])
            }.frame(width: 50)
          }
          Text("Total")
        }.font(roundFont(13)).foregroundStyle(Color.soft)
        ForEach(state.hotels ?? [], id: \.space) { hotel in
          GridRow {
            HStack(spacing: 4) {
              Text(hotel.location.capitalized)
              if hotel.locked { Image(systemName: "lock.fill").font(.caption) }
            }
            Text("\(hotel.value)")
            ForEach(0..<4, id: \.self) { i in
              let owner = hotel.owner == names[i]
              Text("\(hotel.invested[names[i]] ?? 0)")
                .font(roundFont(15, owner ? .heavy : .medium))
                .frame(width: 50, height: 29)
                .background(colors[i].opacity(owner ? 0.35 : 0.07), in: RoundedRectangle(cornerRadius: 8))
                .overlay(RoundedRectangle(cornerRadius: 8).stroke(colors[i], lineWidth: owner ? 2 : 0))
                .accessibilityLabel("\(names[i]) \(hotel.invested[names[i]] ?? 0) coins\(owner ? ", owner" : "")")
            }
            Text("\(hotel.total)")
          }
        }
      }.font(roundFont(14)).monospacedDigit()
      Text("Coins by player  •  Outlined amounts mark the owner")
        .foregroundStyle(Color.soft).font(roundFont(12))
      Divider()
      if let face = state.dkBowser {
        Label("\(face) spaces", systemImage: "arrow.triangle.2.circlepath")
          .font(roundFont(15, .heavy))
        Text(face == "DK" ? "DK invests coins for the player who lands here."
             : "Bowser takes coins from investors in one hotel.")
          .font(roundFont(13, .medium))
      }
    }.padding(20).foregroundStyle(Color.ink).background(Color.white)
  }
}
