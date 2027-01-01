# Wireless GPU Protocol v1 (locked by coordinator, dono app yahi follow karenge)

Transport: HTTP/1.1, port 8765. Wireless = same WiFi par PC ka LAN IP. Cable = USB tethering ya adb reverse, address 127.0.0.1:8765. Dono me protocol ek hi hai.

Pairing: PC app 6 digit code dikhata hai. Android har request me header bhejta hai: X-Pair-Code: <code>. Galat code par PC 403 deta hai. Health bina code ke bhi jawab deta hai taaki phone PC dhoondh sake, lekin frame bina sahi code ke nahi milta.

Endpoints:
1. GET /health -> JSON {"app":"wireless-gpu","version":1,"gpu":"<renderer naam>","gpu_real":true/false,"pair_required":true}
2. GET /frame?yaw=<rad>&pitch=<rad>&zoom=<float>&w=<480|720|960>&t=<seconds> header X-Pair-Code
   -> 200 image/jpeg, headers: X-Render-Ms: <number>, X-Gpu: <renderer naam>, X-Frame-Bytes: <number>
   -> 403 galat code, JSON {"error":"pair code galat hai"}
3. GET /stats header X-Pair-Code -> JSON {"fps":<number>,"frames":<total>,"render_ms_avg":<number>,"gpu":"<naam>","gpu_real":bool,"clients":<number>}

Android frame loop: ek frame aate hi agla maango, beech me intezaar nahi. Lag = request bhejne se frame dikhne tak ka samay ms me, phone par naapo. FPS phone par ginno.

Design tokens (Astryx Neutral dark): background #1b1b1b, surface #262626, text #ffffff, secondary #9e9e9e, border white 10 percent, accent #6d9cfe, Figtree font jahan mile warna system sans, card radius 12, card padding 12, screen padding 16, button height 48, chhota button 36, chip 32, input 40. Koi gradient nahi, koi bada pill nahi. Button sirf 1 ya 2 shabd. Icon aur text exact centre, upar neeche barabar jagah.

## Protocol review sudhaar (endpoint aur header naam bilkul wahi, koi badlav nahi)

Size pakka: w=480 matlab 480x360, w=720 matlab 720x540, w=960 matlab 960x720. JPEG quality 75 pakki rakho. Quality 82 par frame lagbhag 39 percent bada hota hai aur lag badhta hai, dikhne me farak chhota hai.

Parameter pakke: yaw aur pitch radian me. pitch ki seema minus 1.4 se 1.4 tak, server isse bahar ki value seema par rok de. zoom ki seema 0.45 se 2.4 tak, default 1.0. t second me badhta hua samay hai, phone har request me naya t bheje. w teen value ke alawa ho ya koi number padha na jaye to server 400 aur JSON error de, crash kabhi na ho.

Pair code pakka: code 6 digit ki string hai, aage wala zero bhi code ka hissa hai, number bana kar zero mat udao. PC app har baar chalne par naya code banaye. Galat ya khaali code par frame aur stats dono 403 dein, jawab wahi JSON error wala ho. Sirf health bina code ke khula hai. Galat koshish par server 250 ms ruk kar jawab de taaki koi code guess karne ki daud na laga sake. Ye sirf ghar ke LAN aur cable ke liye hai, internet par port 8765 kabhi mat kholo, HTTP me code aur frame saaf dikhte hain.

Header ka matlab pakka: X-Render-Ms me render aur JPEG encode dono ka kul server samay aaye, number ms me, decimal bhi chalega, Android float padhe. X-Frame-Bytes body ke exact bytes ke barabar ho. X-Gpu me sirf ASCII akshar aayein, lamba renderer naam chhota karke bhejo. Har frame jawab me Content-Length exact ho aur Cache-Control: no-store ho. HTTP/1.1 keep alive rakho, Android ek hi connection baar baar use kare, har frame par naya connection lag badhata hai. Server socket par TCP_NODELAY lagao.

Server 0.0.0.0 port 8765 par sune. PC app apne saare IPv4 address dikhaye, WiFi wala bhi aur cable wala bhi, taaki phone me sahi address dala ja sake. Windows Firewall pehli baar puche to Allow dabana padega, warna phone PC tak pahunchega hi nahi.

Stats ka matlab pakka: fps pichle 1 second me poore hue frame. render_ms_avg pichle 60 frame ka average. frames server chalne ke baad kul safal frame. clients pichle 5 second me frame maangne wale alag address ki gintee.

Android loop pakka: ek samay par sirf ek frame request chale. Frame ke bytes milte hi agla frame maango, decode aur screen par dikhne ka intezaar mat karo, decode saath saath chale. Decode busy ho to purana frame chhod do, frame ki line kabhi mat banao, line matlab purana frame aur zyada lag. Request timeout 2000 ms rakho. Fail ho to 500 ms ruk kar pehle health jaancho, phir frame loop dobara shuru karo.

Apne aap quality badlav: pichle 10 frame ka average lag 90 ms se upar jaye to ek step neeche aao, 960 se 720, 720 se 480. Average lag 45 ms se neeche rahe to ek step upar ja sakte ho. Badlav har 3 second me ek baar se zyada nahi, warna size upar neeche nachta rahega.

## Cable raasta pakka

Pehla raasta adb reverse hai, sabse pakka. Phone me USB debugging on karo, data wali cable lagao, PC par server chalao, phir PC par ye exact command chalao:

adb devices
adb reverse tcp:8765 tcp:8765
adb reverse --list

Iske baad phone app me address 127.0.0.1 aur port 8765 dalo, pair code wahi jo PC app dikhaye. Frame cable se jayega, WiFi beech me nahi aayega. Kaam khatm ho to ye command chalao:

adb reverse --remove tcp:8765

Dhyaan rahe, 127.0.0.1 wala address sirf adb reverse par sahi hai.

Doosra raasta USB tethering hai. Phone ki Settings me USB tethering on karo. PC ko ek naya network adapter milega aur PC ko phone se ek naya IPv4 address milega. Phone app me wahi address dalo jo PC app cable wale adapter ke liye dikhaye, example ke taur par 192.168.42.x jaisa address mil sakta hai, aakhri number har baar alag ho sakta hai. 192.168.42.129 aksar phone ka apna gateway address hota hai, wo server ka address nahi hai, use phone me mat dalo. Tethering me PC phone ka internet bhi istemal kar sakta hai, isliye mobile data band karke local address test karna samajhdari hai, data kharcha bachega.

Teesra raasta WiFi hai. PC aur phone ek hi WiFi par rakho, phone me PC ka LAN IPv4 address aur port 8765 dalo.

Teeno raaste par endpoint, header aur pair code ek hi rahenge. Sirf address badlega.

## Lag aur bandwidth ke number

Purane test server par asal naap, 5 frame ka average, JPEG quality 82, scene smooth hai isliye frame chhota hai. 480x360 par 10277 bytes. 720x540 par 17706 bytes. 960x720 par 26668 bytes. Is hisaab se 30 fps par sirf 2.5 Mbps, 4.3 Mbps aur 6.4 Mbps banta hai. Ye sabse halka haal hai, asal game jaisi detail wali tasveer isse kai guna badi hogi, is number par bharosa karke design mat karo.

Detail wali tasveer ka planning number quality 75 par 0.18 byte per pixel rakho. 480x360 par lagbhag 30 KB frame, 20 fps par 5.0 Mbps, 30 fps par 7.5 Mbps. 720x540 par lagbhag 68 KB frame, 20 fps par 11.2 Mbps, 30 fps par 16.8 Mbps. 960x720 par lagbhag 122 KB frame, 15 fps par 14.9 Mbps, 20 fps par 19.9 Mbps, 30 fps par 29.9 Mbps. Quality 82 rakhi to ye number lagbhag 39 percent aur badh jayenge.

PC ke WiFi adapter ka link 78 Mbps hai. Ye kagaz wala rate hai. Asal TCP speed ek hop par lagbhag 35 se 47 Mbps milti hai. PC aur phone dono ek hi router ke WiFi par hon to har frame hawa me do baar safar karta hai, pehle PC se router, phir router se phone, isliye planning 17 se 23 Mbps ki rakho. Is haal me 480 par 30 fps aaram se chalega. 720 par 20 fps safe hai, 30 fps kinare par hai, kabhi chalega kabhi atkega. 960 par 15 fps kinare par hai, 20 aur 30 fps WiFi par mat ummeed karo. PC taar se router se juda ho ya phone ka hotspot ek hop wala raasta ho to 720 par 30 fps aaram se aur 960 par 20 fps mumkin hai.

Lag ka hisaab 720 par aisa banta hai. GPU render 5 se 15 ms. JPEG encode 3 se 10 ms. 68 KB frame 20 Mbps par bhejne me lagbhag 28 ms. Phone par decode 5 se 15 ms. Screen par dikhne ka intezaar 0 se 17 ms. Kul lag aam taur par 50 se 90 ms. 480 par kul 35 se 60 ms. 960 par kul 80 se 140 ms. Cable par bhejne ka samay 70 KB ke liye 6 ms se kam aur aana jaana 1 se 3 ms, isliye cable par 720 ka kul lag 25 se 45 ms ke aas paas rehna chahiye.

Salah pakki: shuruaat 720 se karo. Lag 90 ms se upar jaye to 480 par aao. 960 sirf cable ya tagde WiFi ke liye rakho.

## Protocol v2 stream, FPS 120 raasta

Pehla asal run proof 1 Jan 2027: phone FPS 51, Lag 16 ms, Render 2 ms. PC RX 6500 XT render 3.6 ms. Matlab card 120 FPS ke liye taiyaar hai, rukawat har frame par naya HTTP request aur JPEG decode hai. v2 wahi rukawat hatata hai.

TCP port 8766 par lagatar connection rehta hai. Client pehle ek line JSON bhejta hai jisme code, w aur fps hota hai. Server ek line JSON jawab deta hai jisme ok, codec, encoder, gpu, gpu_real, w aur h hota hai. Galat code par ok false aur connection band.

Uske baad client control line JSON bhejta hai jisme yaw, pitch, zoom, w aur fps hota hai. Ping ke liye ping wala JSON jata hai.

Server binary packet dhakelata hai. Header 22 byte big endian hai: payload_len, type, keyframe, width, height, seq, render_ms aur server_ms. Type 1 H264 access unit hai, type 2 JPEG fallback hai, type 4 pong hai.

Encoder pehle card ka hardware encoder h264_amf hai, phir libx264, phir JPEG fallback. Phone par MediaCodec hardware decode hota hai. Frame pacing target zyada se zyada 120 FPS hai, peeche padne par frame chhod diya jata hai, line nahi banti. Size aur bitrate lag dekh kar badalte hain. Connection toote to phone khud dobara judta hai.

Number ka sach: 120 FPS ka pakka daava phone par proof ke baad hi hoga. 720 size par H264 karib 12 Mbps lega. PC WiFi link 78 Mbps par ye mumkin hai, lekin asal speed signal par hai. Cable par 120 sabse pakka raasta hai. Phone screen refresh rate se zyada FPS dikhega nahi, isliye 120 wali screen par hi poora fayda milega.
