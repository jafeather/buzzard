# Apple TV app art

Bundled art for the tvOS app, made from the hub's logo and mascot by `make_art.py`:

```
pip install cairocffi pillow fonttools brotli
python3 appletv/Art/make_art.py
```

- `Assets.xcassets`: the layered app icon (stage, LED ring, mascot), Top Shelf images, the
  launch image, an offline stage background, the logo and mascot, and the classic colors.
- `Fonts/`: Lilita One and Nunito as TTF (tvOS can't use the hub's WOFF2), with their OFL
  licences.

How the app uses them is in [docs/plans/apple-tv-design.md](../../docs/plans/apple-tv-design.md).
