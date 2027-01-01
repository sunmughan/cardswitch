# CardSwitch Windows App

Phone ka scene is PC par render hota hai. Graphics card OpenGL se mile to
card render karta hai aur window me card ka sach naam dikhta hai. Card na
mile to CPU fallback chalta hai aur window me wahi sach naam dikhta hai.

## Chalana, ek click

1. Zip kholo.
2. `start.bat` par double click karo.
3. Library khud install hogi, pehli baar thoda time lagega.
4. Windows Firewall puche to Allow access dabao.
5. Window me Start dabao.
6. Phone app me window wala address aur 6 digit pair code daalo.
7. Band karne ke liye window me Stop dabao.

## Exact command

Zip kholne ke baad Command Prompt me ye chalao:

```bat
cd /d "%USERPROFILE%\Downloads\cardswitch-windows"
start.bat
```

Library pehle se lagi ho to seedha ye bhi chalega:

```bat
cd /d "%USERPROFILE%\Downloads\cardswitch-windows"
python -m pip install -r requirements.txt
python app.py
```

## Window me kya dikhta hai

1. GPU ka naam, sach wala.
2. Phone se judne ka address, LAN IP aur port 8765.
3. 6 digit pair code, bada aur saaf.
4. Ek main button. Band ho to Start dikhta hai, chalu ho to wahi button Stop ban jata hai.
5. FPS, render time ms me, aur kul frames, live badalte hue.

## Phone kaise judta hai

1. Wireless ke liye phone aur PC ek hi WiFi par rakho, LAN wala address use karo.
2. Cable ka pehla raasta adb reverse hai. Us par phone me address 127.0.0.1:8765 dalo. Ye address sirf adb reverse par sahi hai.
3. Cable ka doosra raasta USB tethering hai. Us par 127.0.0.1 nahi chalega. Phone me wahi address dalo jo PC app Cable Address me dikhaye, wo cable adapter wala address hota hai.
4. Galat pair code par frame nahi milega, server 403 dega.

## Zaroorat

1. Windows PC.
2. Python 3, install ke time Add python.exe to PATH par tick.
3. Pehli baar library install ke liye internet.

## FPS 120 raasta, version 2

Frame ab lagatar TCP connection par port 8766 se dhakel kar jata hai.
Encoder pehle card ka hardware encoder h264_amf hai, phir libx264, phir
JPEG fallback. start.bat ffmpeg na mile to winget se lagane ki koshish
karta hai. Window me encoder ka sach naam dikhta hai.

Number ka sach: pehla run phone par FPS 51, Lag 16 ms, Render 2 ms tha.
Render 120 FPS ke liye taiyaar hai, rukawat frame bhejna thi. Version 2
wahi rukawat hatata hai. 120 FPS ka pakka daava phone par naye run ke
baad hi hoga. Cable par 120 sabse pakka raasta hai.
