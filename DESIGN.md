# Wireless GPU Design Spec v1

Tokens ka source PROTOCOL.md hai, Astryx Neutral dark. Dono app ek hi design bhasha bolenge. Koi gradient nahi, koi bada pill nahi, koi AI slop nahi. AI slop matlab sajawati glow, rang biranga badge, bina kaam ka icon, dohra label.

## 1. Tokens, dono app me same

| Token | Value | Kahan |
|---|---|---|
| Background | #1b1b1b | Screen ke peeche |
| Surface | #262626 | Card, input, chip |
| Text | #ffffff | Title, number, button text |
| Secondary | #9e9e9e | Label, chhoti line, unit |
| Border | white 10 percent | Card aur input ki 1px kinari |
| Accent | #6d9cfe | Sirf main button bhara hua, live dot, chune hue ki kinari |
| Font | Figtree, na mile to system sans | Sab text |
| Card radius | 12 | Har card |
| Card padding | 12 | Card ke andar |
| Screen padding | 16 | Screen kinare se |
| Button height | 48 | Main aur toggle button |
| Chhota button | 36 | Card ke andar ka button |
| Chip height | 32 | Wireless aur Cable chunav |
| Input height | 40 | Address aur code |
| Card gap | 12 | Do card ke beech |

Button radius 12, chip radius 8, input radius 8. Radius height ke aadhe ke barabar kabhi nahi, wahi bada pill hai aur mana hai. Token ke bahar ka rang 0 hoga. Disabled halat ke liye bhi naya rang nahi, secondary text aur surface hi chalega. Frame ke peeche sirf kaala #000000 chalega.

## 2. Type scale

| Naam | Size | Weight | Rang |
|---|---|---|---|
| Screen title | 20 | 600 | #ffffff |
| Number bada | 28 | 600 | #ffffff |
| Number | 16 | 600 | #ffffff |
| Body aur button | 14 | 600 button, 400 body | #ffffff |
| Label | 12 | 500 | #9e9e9e |
| Chhoti line | 12 | 400 | #9e9e9e |

Number tabular figures me, taaki FPS badalne par layout hile nahi. Unit number se chhoti aur secondary.

## 3. Exact centre niyam, global, sakht

1. Har card, tile, button aur chip me icon aur text ek samooh ki tarah exact vertical centre me.
2. Upar aur neeche ki khaali jagah barabar. Icon upar chipkana ya text neeche chipkana mana hai.
3. Button aur chip me text dono disha me centre. Upar se padding dekar centre ka dhokha nahi.
4. Number wali jagah me label aur number ka samooh card ke centre me, card height fixed, number badalne par card hile nahi.
5. Status dot 8 ka gola, label ke saath ek line me centre aligned.
6. Frame ke beech wala text baseline se nahi, apni asal height se centre hoga.

## 4. Button suchi, sirf 1 ya 2 shabd, gin kar

Windows PC, ek main button, do halat:

| Button | Shabd | Height |
|---|---|---|
| Start | 1 | 48 |
| Stop | 1 | 48 |

Android:

| Button | Shabd | Height |
|---|---|---|
| Wireless | 1 | chip 32 |
| Cable | 1 | chip 32 |
| Connect | 1 | 48 |
| Stop | 1 | 48, Connect ki jagah |
| Phone GPU | 2 | 48 |
| PC GPU | 2 | 48 |

Kul alag label 8. Screen par ek samay PC par 1 aur Android par 5 button. 2 shabd se bada button 0. Is suchi ke bahar button banana ho to pehle yahan jodo. Samjhane wali line button ke bahar chhoti line me.

## 5. Windows PC screen

Window chaudaai 420 ke aas paas, height content ke barabar, neeche khaali jagah nahi. Screen padding 16, card gap 12.

1. Header row height 28: title Wireless GPU 20 size left me, right me status dot aur shabd, Live ya Band.
2. GPU card: label GPU, neeche renderer ka asal naam 16 size, neeche chhoti line me asal GPU hai ya CPU fallback. Banaya hua naam nahi.
3. Pair card: label Pair Code, beech me 6 digit code 28 size centre me, safed rang me. Accent rang code par nahi, accent sirf main button ke liye hai.
4. Address card: do line, har line height 36, beech me halki border. WiFi Address aur IP port 8765 ke saath, Cable Address aur 127.0.0.1:8765.
5. Stats row: teen card barabar chaudaai, height 64. FPS, Render, Frames. Label upar 12 secondary, number 16 neeche, samooh exact centre. Render ke saath ms unit chhota.
6. Ek main button poori chaudaai height 48. Start accent bhara hua safed text ke saath, Stop surface aur border ke saath. Start aur Stop dono ek saath kabhi nahi, disabled wala dusra button nahi.
7. Neeche chhoti line centre me: Phone aur PC ek hi WiFi par rakho.

## 6. Android screen

Ek screen, frame sabse upar ke hisse me dikhega, scroll ke neeche nahi chhupega. Screen padding 16, card gap 12.

1. Header row: title Wireless GPU 20 size, right me status dot aur shabd.
2. Frame card: 16:9 anupaat, radius 12, border white 10 percent, peeche kaala. Jod na ho to beech me secondary ek line: Frame yahan dikhega. Neeche Zoom label aur slider, slider ka rang accent aur secondary se hi hoga, system ka default rang nahi aayega.
3. Stats row: teen card barabar chaudaai height 64. FPS, Lag, Render. Label upar, number neeche, samooh exact centre, unit chhota secondary. Ek line me chipka hua stats text nahi.
4. Jod card: label PC Address, input height 40 radius 8. Address pehle se namuna IP bhara nahi hoga, placeholder secondary me hoga, asal IP user likhega ya Cable chunne par 127.0.0.1:8765 aayega. Neeche label Pair Code, input height 40, 6 digit, number keyboard.
5. Wireless aur Cable chip ek row me barabar chaudaai, height 32, radius 8. Chuna hua chip accent kinari aur accent text, bhara hua accent nahi.
6. Connect main button poori chaudaai height 48 accent bhara hua. Chalne par wahi button Stop banega, surface aur border ke saath.
7. Graphics row: Phone GPU aur PC GPU do button height 48 barabar chaudaai. Chuna hua accent kinari aur accent text, bhara hua accent nahi, kyunki bhara accent sirf Connect ka hai.
8. Galat code par ek line safed text me: Pair code galat hai. Laal rang token me nahi, isliye laal kabhi nahi.

## 7. Rang aur sajawat

1. Gradient 0, har jagah.
2. Bhara hua accent ek samay me sirf 1 button par.
3. Laal, hara, peela 0.
4. Shadow nahi ya bahut halki, card border se alag dikhega.
5. Har label ke aage icon lagana AI slop hai, mana hai.
6. Bada pill 0, chip radius 8.
7. Cube ya frame ke andar ki drawing scene hai, UI nahi, us par token nahi lagega. Lekin frame ka khaali peeche wala rang sirf kaala hoga.

## 8. Audit checklist, har delivery par ginno

1. Gradient ginno, jawab 0.
2. Token se bahar ke rang ginno, jawab 0, frame ke kaale ko chhod kar.
3. Bade pill ginno, jawab 0.
4. Har button ke shabd ginno, 2 se bada 0.
5. Naap likho: card radius 12, card padding 12, screen padding 16, button 48, chip 32, input 40.
6. Icon aur text centre jaancho, upar neeche barabar hai ya nahi.
7. Number wali jagah fixed height hai ya nahi.
8. Bhara hua accent ginno, 1 se zyada nahi.
9. Window ya screen ke neeche bina kaam ki khaali jagah ginno, jawab 0.
