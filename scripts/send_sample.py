import argparse
import math
import struct
import urllib.request


def pcm_sine(sample_rate: int, seconds: float, hz: float = 440.0) -> bytes:
    frames = int(sample_rate * seconds)
    output = bytearray()
    for i in range(frames):
        sample = int(0.2 * 32767 * math.sin(2 * math.pi * hz * i / sample_rate))
        output.extend(struct.pack("<h", sample))
    return bytes(output)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8000/webhook")
    parser.add_argument("--uid", default="test-user")
    parser.add_argument("--sample-rate", type=int, default=16000)
    parser.add_argument("--seconds", type=float, default=2.0)
    args = parser.parse_args()

    url = f"{args.url}?sample_rate={args.sample_rate}&uid={args.uid}&lat=37.7749&lon=-122.4194"
    request = urllib.request.Request(
        url,
        data=pcm_sine(args.sample_rate, args.seconds),
        headers={"Content-Type": "application/octet-stream"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        print(response.status)
        print(response.read().decode("utf-8"))


if __name__ == "__main__":
    main()
