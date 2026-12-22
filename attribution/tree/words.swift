import Foundation
import NaturalLanguage
guard let encoder = NLEmbedding.wordEmbedding(for: .english) else {
    FileHandle.standardError.write(Data("Missing local English word embeddings\n".utf8))
    exit(2)
}
while let line = readLine() {
    guard let text = try? JSONDecoder().decode(String.self, from: Data(line.utf8)),
          let vec = encoder.vector(for: text) else { print("[]"); continue }
    let data = try JSONEncoder().encode(vec)
    print(String(decoding: data, as: UTF8.self))
}
