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
