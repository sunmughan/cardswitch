<p align="center">
  <img src="icon.png" width="140" alt="CardSwitch icon">
</p>

<h1 align="center">CardSwitch</h1>

<p align="center">
  <b>Phone ka GPU ya PC ka card, ek switch se chuno.</b><br>
  Idle PC ki graphics taqat phone ke kaam lao, cable se bhi aur wireless bhi.
</p>

<p align="center">
  <img alt="Android" src="https://img.shields.io/badge/Android-app-6d9cfe">
  <img alt="Windows" src="https://img.shields.io/badge/Windows-app-64af4c">
  <img alt="Cable" src="https://img.shields.io/badge/Cable-ready-262626">
  <img alt="Wireless" src="https://img.shields.io/badge/Wireless-ready-262626">
</p>

---

## CardSwitch kya hai

Har ghar me ek PC hota hai jo din ke zyada samay idle pada rehta hai. Uske andar ek graphics card hota hai jo phone ke GPU se kahin zyada taqatwar hai. Dusri taraf phone haath me rehta hai, lekin bhaari graphics kaam me garam ho jata hai aur frame girne lagta hai.

CardSwitch in dono ko jodta hai. Phone graphics ka kaam bhejta hai, PC ka card render karta hai, aur bana hua frame wapas phone par aata hai. Phone par ek switch hai, **Phone GPU** ya **PC GPU**. Ghar par ho to PC ka card, bahar ho to phone ka apna GPU.

> Ye pehla version judna aur render sabit karta hai. Emulator aur heavy processing ko isi raaste se jodna agla kadam hai.

## Ek nazar me

| Cheez | Detail |
| --- | --- |
| Phone app | Android, bina kisi permission ke start |
| PC app | Windows, ek click start |
| Raasta | Cable aur wireless, dono |
| Pairing | 6 digit pair code |
| Frame size | 480, 720 aur 960, lag dekh kar khud badalta hai |
| Number | FPS, Lag aur Render time live |
| Design | Astryx Neutral dark, saaf aur halka |

## Architecture

CardSwitch layer me bana hai. Har layer ka ek hi kaam hai, isliye koi hissa badalna ho to baaki nahi tootta.

```mermaid
flowchart LR
    subgraph Phone["Phone App"]
        A["Switch<br/>Phone GPU ya PC GPU"]
        B["Scene Order<br/>angle, zoom, size"]
        C["Frame View<br/>touch aur pinch"]
        D["Number Card<br/>FPS, Lag, Render"]
    end
    subgraph Raasta["Raasta"]
        E["Cable<br/>sabse kam lag"]
        F["Wireless<br/>WiFi par azaadi"]
    end
    subgraph PC["PC App"]
        G["Pair Check<br/>6 digit code"]
        H["Render Engine<br/>graphics card"]
        I["Frame Pack<br/>JPEG frame"]
        J["Stats<br/>FPS aur samay"]
    end
    A --> B --> E --> G
    B --> F --> G
    G --> H --> I --> C
    H --> J --> D
```

### Layer dar layer

| Layer | Kahan hai | Kaam |
| --- | --- | --- |
| Switch layer | Phone | Phone GPU ya PC GPU chunna, cable ya wireless chunna |
| Order layer | Phone | Scene ka angle, zoom aur size bhejna |
| Raasta layer | Cable ya WiFi | Order PC tak aur frame phone tak le jana |
| Pair layer | PC | 6 digit code se sahi phone ko hi andar aane dena |
| Render layer | PC | Graphics card se scene banana |
| Frame layer | PC se phone | Bana frame pack karke bhejna |
| Number layer | Dono | FPS, Lag aur Render time sach dikhana |

## Ek frame ka safar

```mermaid
sequenceDiagram
    participant Phone
    participant PC
    participant Card as Graphics Card
    Phone->>PC: Scene order aur pair code
    PC->>PC: Pair code jaanch
    PC->>Card: Scene render karo
    Card-->>PC: Bana hua frame
    PC-->>Phone: JPEG frame aur number
    Phone->>Phone: Frame dikhao, number badlo
```

1. Phone par ungli ghumao, scene ka naya angle banta hai.
2. Order pair code ke saath PC ko jata hai.
3. PC pehle code jaanchta hai, galat code par darwaza band.
4. Graphics card scene render karta hai.
5. Frame pack hokar phone par wapas aata hai.
6. Phone frame dikhata hai aur FPS, Lag, Render number badal deta hai.

## GPU aur RAM ka kaam

PC ki taqat sirf card nahi hai. Processor, RAM aur card teeno milkar kaam karte hain, aur har ek ka kaam alag hai.

| Hissa | Kaam |
| --- | --- |
| Phone RAM | Frame dikhana aur touch sambhalna |
| PC RAM | Bhaari data aur scene ki taiyaari |
| Card memory | Render ke samay ki tasveer aur texture |
| PC processor | Kaam baantna aur order sambhalna |
| Graphics card | Asli render, sabse bhaari hissa |

Ek sach saaf hai. PC ki RAM phone ki apni RAM nahi banegi, kyunki RAM ka kaam pal bhar me hota hai aur WiFi uske saamne dheema hai. Sahi tareeka kaam PC ko bhejna hai, taaki processor, RAM aur card teeno ka poora fayda mile aur result phone par aaye.

## Cable ya wireless

| Baat | Cable | Wireless |
| --- | --- | --- |
| Lag | Sabse kam | Thoda zyada |
| Speed | Sabse zyada | WiFi par nirbhar |
| Azaadi | Taar se bandha | Phone haath me ghumao |
| Best size | 960 aaram se | 480 aur 720 safe |
| Kab use karo | Ghar baith kar khelna | Sofa ya bistar se |

Dono option app me hain. Cable laga ho to cable wala raasta, na laga ho to wireless wala. Switch tumhare haath me hai.

## Kaise chalega

### PC par

Windows package kholo aur `start.bat` chalao. Library khud install hogi. Window me GPU ka sach naam, phone address aur 6 digit pair code dikhega. **Start** dabao.

Haath se command chalana ho to package folder me ye exact command hai:

```
python -m pip install moderngl pillow numpy
python app.py
```

Card mile to window me asal card ka naam aayega. Card na mile to CPU fallback sach likha aayega, jhootha daava kabhi nahi hoga.

### Phone par

APK install karo. PC window wala address aur pair code daalo. **Connect** dabao. **PC GPU** switch on karo. Ungli drag se scene ghoomega, pinch aur slider se zoom hoga. FPS, Lag aur Render ke number live dikhenge.

### Cable se jodo

Phone me USB debugging on karo, data wali cable lagao, PC par ye exact command chalao:

```
adb devices
adb reverse tcp:8765 tcp:8765
adb reverse --list
```

Phone app me address `127.0.0.1` dalo, pair code wahi jo PC app dikhaye. Kaam khatm ho to:

```
adb reverse --remove tcp:8765
```

### Wireless se jodo

PC aur phone ek hi WiFi par rakho. Phone app me PC ka LAN address dalo. Windows Firewall puche to **Allow access** dabao.

## Number ka sach

PC WiFi link 78 Mbps par naapa gaya hisaab ye hai:

| Size | FPS | Haal |
| --- | --- | --- |
| 480 | 30 | Safe |
| 720 | 20 | Safe |
| 720 | 30 | Kinare par |
| 960 | 15 | Kinare par, cable best |

Lag ka andaaz wireless par 35 se 90 ms size ke hisaab se hai. Cable par 720 ka lag 25 se 45 ms rehna chahiye. JPEG quality 75 pakki hai. Poora hisaab `PROTOCOL.md` me hai.

## Suraksha

| Baat | Kaise |
| --- | --- |
| Pair code | 6 digit, bina code frame band |
| Galat code | Turant reject |
| App permission | Start par koi permission nahi |
| Data | Sirf ghar ke network me, bahar nahi |

## Design

Design Astryx Neutral dark par hai. Gehra background, saaf card, ek hi accent rang, koi gradient nahi, koi bada pill nahi. Har button ek ya do shabd ka hai. Icon me koi shabd nahi, sirf nishan hai, phone aur graphics card ke beech do teer, chhote size par bhi pehchana jata hai.

## Aage ka raasta

1. Pehla run PC par, card ka naam aur number proof.
2. Emulator ko is raaste se jodna, PS2 pehle, PS3 uske baad.
3. Video render aur AI ka bhaari kaam PC ko bhejna.
4. Lag aur kam karna, frame pehle se taiyaar rakhna.
5. Graphics switching har kaam ke liye, ek switch se.

## Project ke hisse

| File | Kaam |
| --- | --- |
| `android/` | Phone app |
| `windows/` | PC app |
| `PROTOCOL.md` | Dono app ke beech ka pakka niyam |
| `DESIGN.md` | Design ke niyam |
| `protocol-test.py` | Judne ka test, 23 jaanch |

Protocol test chalana ho to server chalte hue ye exact command hai. Code PC app wala 6 digit pair code hai:

```
python protocol-test.py http://127.0.0.1:8765 123456
```

---

<p align="center">
  <b>CardSwitch</b> · Codeair Software Solutions · codeair.tech
</p>
