# CardSwitch Windows App

Proper Windows application hai. Python script alag se chalane ki
zaroorat nahi hai.

## Install

CardSwitchSetup.exe chalao. App Program Files me install hoga,
Start menu shortcut banega, firewall rule lagega, Windows ke saath
auto start on rahega.

## App kya karta hai

1. Ek hi exe ke andar dono server chalte hain. Remote Vulkan frame
   server port 8770 protocol 3, stream server port 8765 aur 8766.
2. Window band karne par app system tray me chala jata hai. Server
   band nahi hota. Tray icon par Open, Start, Stop, Quit milta hai.
3. Watchdog har 5 second me dono server check karta hai. Koi server
   gir jaye to wahi dobara chalu ho jata hai.
4. Dusri copy khulne par pehli window saamne aa jati hai. Do app
   ek saath kabhi nahi chalte.
5. Pair code ek baar banta hai aur hamesha wahi rehta hai. Window
   me address, pair code, graphics card aur jude phone dikhte hain.

## Pair code badalna

CardSwitch.exe --code 123456 ek baar chalao. Naya code save ho
jayega aur dono server wahi code use karenge.
