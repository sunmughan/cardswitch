<p align="center">
  <img src="icon.png" width="120" alt="CardSwitch icon">
</p>

# CardSwitch

Use your PC graphics card from your phone.

![Phone to PC graphics card](docs/flow.png)

Your phone sends the work. Your PC card renders it. The frame comes back to your phone.

## See It Move

![Frame trip animation](docs/frame-trip.gif)

One frame goes to the PC. The finished frame comes back.

## One Frame Trip

![One frame trip](docs/frame-trip.png)

This trip repeats many times each second. That is why the scene moves.

## Connect Once

![Connect once](docs/connect-once.png)

Type the PC address and pair code one time. The phone saves both. Next time, open the app and it connects on its own. No code again.

The PC also keeps the same pair code after a restart.

## Run On PC

Open the Windows folder. Run this file:

```bat
start.bat
```

Tap **Start**. The window shows the address and pair code.

Exact command:

```bat
cd /d "%USERPROFILE%\Downloads\cardswitch-windows"
start.bat
```

## Run On Phone

[Download the latest APK](https://github.com/sunmughan/cardswitch/releases/latest)

Install it. Type the address and pair code from the PC window. Tap **Connect**.

First time only: if an old CardSwitch is already on the phone, remove it once, then install this one. After that, every new build installs over the old one. Your saved address and code stay.

## Two Ways To Connect

**Wireless** uses your WiFi. Keep the phone and PC on the same WiFi.

**Cable** uses a USB cable. It is the steadier path.

## What You See

Shown FPS counts only frames you really see on the screen. It never goes above your screen refresh rate. A small line below shows how many frames come from the PC each second. Lag and Render time sit beside it. Drag to rotate. Pinch to zoom.

Switch between **Phone GPU** and **PC GPU** any time.

## Honest Limits

This app proves the path today. The scene renders on the PC card and shows on the phone.

It does not make the PC card a part of the phone. Games and emulators need their own link to use it. That is the next step.

WiFi speed changes the result. A weak WiFi link means lower frame size. The app lowers the size on its own when lag rises.

## Built By

Codeair Software Solutions. [codeair.tech](https://codeair.tech)
