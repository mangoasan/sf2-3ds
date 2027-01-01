import AVFoundation
import CoreVideo
import Foundation
// frames.swift INPUT OUTPUT: every frame as 4:2:0 planes of the original size (Y, then CbCr); prints size, frames and times.
let args = CommandLine.arguments
let asset = AVURLAsset(url: URL(fileURLWithPath: args[1]))
let sem = DispatchSemaphore(value: 0)
Task {
    let track = try! await asset.loadTracks(withMediaType: .video)[0]
    let size = try! await track.load(.naturalSize), rate = try! await track.load(.nominalFrameRate)
    let reader = try! AVAssetReader(asset: asset)
    let out = AVAssetReaderTrackOutput(track: track, outputSettings: [kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_420YpCbCr8BiPlanarFullRange])
    reader.add(out); reader.startReading()
    FileManager.default.createFile(atPath: args[2], contents: nil)
    let file = FileHandle(forWritingAtPath: args[2])!
    var n = 0, first = -1.0, last = 0.0
    while let sample = out.copyNextSampleBuffer(), let image = CMSampleBufferGetImageBuffer(sample) {
        CVPixelBufferLockBaseAddress(image, .readOnly)
        for plane in 0..<2 {
            let base = CVPixelBufferGetBaseAddressOfPlane(image, plane)!, stride = CVPixelBufferGetBytesPerRowOfPlane(image, plane)
            let h = CVPixelBufferGetHeightOfPlane(image, plane), w = CVPixelBufferGetWidth(image)
            for y in 0..<h { file.write(Data(bytes: base + y * stride, count: w)) }
        }
        CVPixelBufferUnlockBaseAddress(image, .readOnly)
        last = CMTimeGetSeconds(CMSampleBufferGetPresentationTimeStamp(sample)); if first < 0 { first = last }
        n += 1
    }
    print("\(Int(size.width)) \(Int(size.height)) \(rate) \(n) \(first) \(last)")
    sem.signal()
}
sem.wait()
