# Simple Video Converter

Convert videos to WMV, MP4 and other formats. Pick your videos, pick a format, click Convert.

EasyWorship plays WMV videos best. HandBrake cannot make WMV. This app can. Volunteers do not need to use a terminal.

This app is not affiliated with EasyWorship.

## Download

1. Go to the [Releases page](https://github.com/TjandraD/simple-video-converter/releases/latest).
2. Download `SimpleVideoConverter.exe`.
3. Double-click the file.

Windows SmartScreen may say "Windows protected your PC". The app is not signed. Click "More info", then click "Run anyway".

You do not need to install anything. The converter (ffmpeg) is built in.

## How to use

1. Click "Choose videos" and select one or more videos.
2. Pick a format in "Convert to". WMV is the default.
3. Pick a video size. Keep "Keep original size" if you are not sure.
4. Click "Change" if you want to save in another folder. Otherwise each new video goes next to the original.
5. Click "Convert".
6. Wait for the progress bars to finish.
7. Click "Open output folder" to see your new videos.

The app never replaces your original videos. If a file with the same name exists, the app adds (1), (2) and so on.

## Formats

| Format | Use it for |
| --- | --- |
| WMV (Windows Media) | EasyWorship. This is the default. |
| MP4 (H.264) | Almost every player and phone |
| AVI (MPEG-4 / MP3) | Older players |
| MOV (H.264) | Apple and ProPresenter |
| MPG (MPEG-2) | DVD style video |
| WebM (VP9) | Web pages |
| MP3 | Audio only |
| WMA | Audio only, Windows Media |

## Tips for EasyWorship

- Use WMV.
- If your video is 4K, pick 1080p. Playback stays smooth.

## For developers

Run the app from source. You need Python 3.12 or newer and ffmpeg on your PATH.

```
pip install -r requirements-dev.txt
python main.py
```

Run the tests:

```
pytest -q
```

GitHub Actions builds the Windows exe. To make a release, push a tag:

```
git tag v1.0.0 && git push --tags
```

The workflow attaches `SimpleVideoConverter.exe` to the new release.

## License

The app is MIT licensed. See `LICENSE`.

The Windows exe includes an ffmpeg build from gyan.dev. That build is licensed GPLv3. See [ffmpeg legal](https://ffmpeg.org/legal.html). Find the build and its source at [gyan.dev](https://www.gyan.dev/ffmpeg/builds/).
