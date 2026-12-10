# Pocket Radar Scope

A phone web app that shows people moving around you, using an Ai-Thinker Rd-03D or HLK-LD2450 24 GHz radar plugged into an Android phone over USB (CP2102 adapter + USB-C OTG).

Live app: https://theisraelboyd-ai.github.io/pocket-radar/

- Open it in Chrome on Android, plug in the radar, tap **Connect**.
- On connect the app switches the radar to multi-target tracking (up to 3 people).
- No radar? Tap **Demo** for simulated targets.

## Calibrate

Tap **Calibrate** (settings are kept on the phone, separately for the front and rear radar).

- **Guided check**: stand still at a measured distance straight out from the radar, then step to the phone's right. Sets distance scale, turn and left/right swap.
- **Mounting**: the same three settings by hand.
- **Noise**: ignore closer / farther than, smoothing, how many frames a person must appear in before showing, and **Learn empty room** to ignore fixed ghost spots.
- **Record a test walk**: the phone speaks each step (empty room, distance line at 1 to 5 m, angle arc at 2.5 m, standing still, free walk) and records every raw frame. Save the file, then run:

```
python3 tools/analyse_walk.py radar-walk-*.json
```

It prints accuracy per spot, ghost spots, how well a still person is kept, drop-outs, and suggested calibration values.

## Radar bridge firmware

`firmware/` holds the ESP32 bridge (ESP32-C3 SuperMini for one radar, Waveshare ESP32-S3-Zero for front + rear). GitHub Actions builds it on every change and publishes the images; flash a board from Chrome on a computer at https://theisraelboyd-ai.github.io/pocket-radar/flash/
