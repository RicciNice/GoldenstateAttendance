"""
One-time setup (needs internet ONCE): downloads Tailwind CSS and FontAwesome
into the vendor/ folder so the system looks identical with NO internet.

Run:  python setup_offline.py
"""
import json
import re
import ssl
import urllib.request
from pathlib import Path

VENDOR = Path(__file__).resolve().parent / "vendor"
FA = "https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0"
UA = {"User-Agent": "Mozilla/5.0"}


def get(url: str) -> bytes:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60, context=ssl.create_default_context()) as r:
        return r.read()


def save(rel: str, data: bytes):
    p = VENDOR / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    print(f"  saved vendor/{rel}  ({len(data) // 1024} KB)")


def main():
    print("Downloading Tailwind CSS ...")
    save("tailwindcss.js", get("https://cdn.tailwindcss.com/3.4.17"))

    print("Downloading FontAwesome 6.4.0 ...")
    css = get(f"{FA}/css/all.min.css").decode("utf-8")
    save("fontawesome/css/all.min.css", css.encode("utf-8"))
    fonts = sorted(set(re.findall(r"\.\./webfonts/([\w\-.]+\.(?:woff2|ttf))", css)))
    for f in fonts:
        save(f"fontawesome/webfonts/{f}", get(f"{FA}/webfonts/{f}"))

    print("Downloading jsQR (QR scanner) ...")
    save("jsQR.js", get("https://cdn.jsdelivr.net/npm/jsqr@1.4.0/dist/jsQR.js"))

    print("Downloading MediaPipe face detector (blink/smile anti-spoofing) ...")
    MP = "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.14"
    save("mediapipe/vision_bundle.mjs", get(f"{MP}/vision_bundle.mjs"))
    for w in ("vision_wasm_internal.js", "vision_wasm_internal.wasm",
              "vision_wasm_nosimd_internal.js", "vision_wasm_nosimd_internal.wasm"):
        save(f"mediapipe/{w}", get(f"{MP}/wasm/{w}"))
    save("mediapipe/face_landmarker.task", get(
        "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task"))

    print("Downloading face-api.js (face recognition: who is this?) ...")
    FA_API = "https://cdn.jsdelivr.net/npm/@vladmandic/face-api@1.7.12"
    save("face-api/face-api.js", get(f"{FA_API}/dist/face-api.js"))
    for m in ("tiny_face_detector_model", "face_landmark_68_model", "face_recognition_model"):
        manifest = get(f"{FA_API}/model/{m}.json")
        save(f"face-api/model/{m}.json", manifest)
        for shard in json.loads(manifest)["weightsManifest"][0]["paths"]:
            save(f"face-api/model/{shard}", get(f"{FA_API}/model/{shard}"))

    print("\nDone. The system now works fully offline.")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"\nDownload failed: {e}\nCheck your internet connection and run again.")
