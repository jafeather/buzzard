# Apple apps' art

Bundled art for the tvOS app and the iPhone and iPad host app, made from the hub's logo and mascot by `make_art.py`:

```
pip install cairocffi pillow fonttools brotli
python3 appletv/Art/make_art.py
```

- `Assets.xcassets`: the layered app icon (stage, LED ring, mascot), Top Shelf images, the
  launch image, an offline stage background, the logo and mascot, and the classic colors.
- `Host.xcassets`: the iPhone and iPad app's icon, logo, launch logo, mascot, stage and the same colors.
- `Fonts/`: Lilita One and Nunito as TTF (tvOS can't use the hub's WOFF2), with their OFL
  licences.

How the app uses them is in [docs/plans/apple-tv-design.md](../../docs/plans/apple-tv-design.md).
