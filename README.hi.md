# ToonToon: हाई-परफॉर्मेंस यूनिफ़ाइड एनिमेशन पाइपलाइन

[English](README.md) | **हिन्दी**

[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

यह [Carykh के `lazykh`](https://github.com/carykh/lazykh) एनिमेशन सिस्टम का पूरा रीफ़ैक्टर है। इसे **एक ही प्रोडक्शन-रेडी Python इंजन** में बदला गया है, जो बीच की डिस्क I/O हटाकर फ़्रेम सीधे FFmpeg को स्ट्रीम करता है।

## ToonToon क्या है?

ToonToon एक तेज़ एनिमेशन रेंडरिंग इंजन है जो:

✅ इमोशन टैग (`<happy>`, `<sad>` आदि) वाली **एनोटेटेड कहानी की स्क्रिप्ट** लेता है  
✅ फ़्रेम-सटीक लिप-सिंक के लिए **वॉइस ऑडियो को Gentle API** से प्रोसेस करता है  
✅ कैश किए गए PNG एसेट्स से **30 FPS एनिमेशन फ़्रेम** बनाता है  
✅ बिना किसी अस्थायी फ़ाइल के **सीधे FFmpeg को स्ट्रीम** करता है  
✅ FFmpeg फ़िल्टर से **बैकग्राउंड म्यूज़िक मिक्स** करता है (वैकल्पिक)  

## पुराने सिस्टम की समस्याएँ

मूल `lazykh` सिस्टम में कुछ बड़ी रुकावटें थीं:

| समस्या | समाधान |
|-------|----------|
| **डिस्क I/O की रुकावट** | रेंडरिंग में 90,000+ PNG फ़ाइलें लिखकर तुरंत वापस पढ़ी जाती थीं → **अब कच्चे फ़्रेम सीधे FFmpeg के stdin में स्ट्रीम होते हैं** |
| **फ़्रेम डुप्लिकेशन का ओवरहेड** | मिलते-जुलते फ़्रेम डिस्क पर `shutil.copyfile()` से कॉपी होते थे → **अब इन-मेमोरी फ़्रेम स्टेट कैश है** |
| **ऑडियो मिक्सिंग की जटिलता** | `scipy` के साथ हाथ से लिखे Python मैट्रिक्स लूप → **अब FFmpeg के नेटिव ऑडियो फ़िल्टर इस्तेमाल होते हैं** |
| **बिखरा हुआ कॉन्फ़िगरेशन** | 5 से ज़्यादा स्क्रिप्ट में हार्डकोडेड कॉन्स्टेंट → **अब एक `src/config.py` है जिसमें type-safe dataclass हैं** |

## क्विक स्टार्ट

### 1. डिपेंडेंसी इंस्टॉल करें

```bash
# ToonToon क्लोन करें
git clone https://github.com/uditbaliyan/toon_toon_mosi.git
cd toon_toon_mosi

# Python पैकेज इंस्टॉल करें
pip install -r requirements.txt

# FFmpeg इंस्टॉल करें
brew install ffmpeg  # macOS
# या
sudo apt-get install ffmpeg  # Ubuntu/Debian
```

### 2. Gentle API सर्विस चालू करें

```bash
docker run -d -p 8765:8765 lowerquality/gentle
```

### 3. अपने एसेट्स तैयार करें

कैरेक्टर एसेट्स को इस तरह रखें:

```
assets/characters/cary/
├── character_manifest.json
├── mouthCoordinates.csv
├── poses/
│   └── pose0001.png से pose0090.png तक
└── mouths/
    └── mouth0001.png से mouth0022.png तक
```

### 4. पाइपलाइन चलाएँ

```bash
uv run main.py --script story.txt --audio voice.wav --character cary --output animation.mp4 --bg_music background.wav --music_volume 0.044
```

## आर्किटेक्चर

पाइपलाइन एक ही लगातार प्रवाह में चलती है:

```
स्क्रिप्ट + ऑडियो
     │
     ├─→ Parser     (इमोशन और फ़ॉर्मैटिंग निकालता है)
     ├─→ Aligner    (Gentle API से स्पीच अलाइनमेंट)
     ├─→ Scheduler  (फ़ोनेम को माउथ शेप से जोड़ता है)
     ├─→ Renderer   (मेमोरी में इमेज कंपोज़ करता है)
     └─→ Compositor (FFmpeg को स्ट्रीम करता है)
            │
            └─→ output.mp4
```

**फ़्रेम बनाते समय डिस्क I/O शून्य** — सब कुछ RAM से होकर गुज़रता है।

## हिन्दी लिप-सिंक (`--lang hi`)

```bash
pip install epitran
mfa model download acoustic english_us_arpa
mfa model download dictionary english_us_arpa
python main.py --script sample/story_hi.txt --audio voice_hi.wav --lang hi --output hi.mp4
```

MFA में **हिन्दी का कोई तैयार acoustic model नहीं है** (सिर्फ़ हिन्दी dictionary है, जो असल में Epitran का आउटपुट है)।
इसलिए हर देवनागरी शब्द को Epitran से IPA, फिर ARPABET में बदलकर अंग्रेज़ी मॉडल से अलाइन किया जाता है (`src/hindi.py`)।
आउटपुट फ़ोनेम ARPABET हैं, इसलिए scheduler, blender और renderer में कोई बदलाव नहीं करना पड़ा।

* स्क्रिप्ट देवनागरी में लिखें; `।` अपने आप संभल जाता है।
* Epitran कुछ शब्दों में schwa गलत हटाता/रखता है। ऐसे शब्द `--hindi_overrides fixes.tsv` (`शब्द<TAB>ipa फ़ोनेम`) से ठीक करें।
* सबटाइटल के लिए देवनागरी फ़ॉन्ट चाहिए (`apt-get install fonts-noto-core`)।
* `--lang hi` के साथ `--aligner mfa` ज़रूरी है (Gentle सिर्फ़ अंग्रेज़ी के लिए है)।

**जाँच की स्थिति:** `espeak-ng` की कृत्रिम हिन्दी आवाज़ पर (जहाँ शब्दों की सही सीमाएँ पता थीं) शब्द-आरंभ की औसत त्रुटि 15 ms रही
(79% एक फ़्रेम के भीतर)। **असली इंसानी हिन्दी रिकॉर्डिंग पर अभी परखा नहीं गया है**; अपनी रिकॉर्डिंग पर
`python tools/check_lipsync.py --lang hi ...` चलाकर देखें।

## डॉक्यूमेंटेशन

- **[आर्किटेक्चर और डिज़ाइन](docs/architecture.md)** — सिस्टम डिज़ाइन की गहरी जानकारी
- **[API रेफ़रेंस](docs/reference.md)** — सभी मॉड्यूल का पूरा विवरण
- **[कैरेक्टर ऑनबोर्डिंग](docs/guides.md)** — नए कैरेक्टर प्रोफ़ाइल जोड़ना
- **[कॉन्फ़िगरेशन](docs/config.md)** — कॉन्स्टेंट और सेटिंग बदलना

### डॉक्स को लोकल पर बनाना

```bash
# mkdocs इंस्टॉल करें
pip install mkdocs mkdocs-material mkdocstrings[python]

# बिल्ड करें और चलाएँ
mkdocs serve
# http://localhost:8000 खोलें
```

## प्रोजेक्ट स्ट्रक्चर

```
toonton/
├── src/
│   ├── models.py           # type-safe डेटा कंटेनर
│   ├── config.py           # ग्लोबल कॉन्स्टेंट और मैपिंग
│   ├── parser.py           # इमोशन निकालने वाला स्क्रिप्ट पार्सर
│   ├── aligner.py          # Gentle API क्लाइंट
│   ├── scheduler.py        # फ़्रेम-स्तर का एनिमेशन शेड्यूलर
│   ├── renderer.py         # इन-मेमोरी इमेज कंपोज़िशन (OpenCV)
│   └── compositor.py       # FFmpeg सबप्रोसेस संचालन
├── main.py                 # CLI ऑर्केस्ट्रेटर
├── requirements.txt        # Python डिपेंडेंसी
├── mkdocs.yml              # डॉक्यूमेंटेशन कॉन्फ़िग
├── README.md               # अंग्रेज़ी README
├── README.hi.md            # यह फ़ाइल (हिन्दी README)
└── docs/
    ├── index.md
    ├── architecture.md
    ├── reference.md
    ├── guides.md
    └── config.md
```

## कमांड-लाइन विकल्प

```
usage: main.py [-h] --script SCRIPT --audio AUDIO [--character CHARACTER]
               --output OUTPUT [--bg_video BG_VIDEO] [--bg_music BG_MUSIC]
               [--music_volume MUSIC_VOLUME]

ToonToon: High-Performance Animation Pipeline

विकल्प:
  -h, --help            यह सहायता संदेश दिखाकर बाहर निकलें
  --script SCRIPT       एनोटेटेड कहानी स्क्रिप्ट (.txt) का पथ
  --audio AUDIO         वॉइस ऑडियो ट्रैक (.wav) का पथ
  --character CHARACTER कैरेक्टर प्रोफ़ाइल डायरेक्टरी का नाम (डिफ़ॉल्ट: cary)
  --output OUTPUT       आउटपुट वीडियो (.mp4) सेव करने का पथ
  --bg_video BG_VIDEO   ऊपर लगाने के लिए वैकल्पिक बैकग्राउंड वीडियो
  --bg_music BG_MUSIC   मिक्स करने के लिए वैकल्पिक बैकग्राउंड म्यूज़िक ट्रैक
  --music_volume MUSIC_VOLUME
                        बैकग्राउंड म्यूज़िक का वॉल्यूम गुणक (डिफ़ॉल्ट: 0.044)
```

## उदाहरण वर्कफ़्लो

### स्क्रिप्ट का फ़ॉर्मैट

अपनी स्क्रिप्ट में इमोशन टैग और लाइन ब्रेक लगाएँ:

```
<explain> नमस्ते! चलो, मैं तुम्हें एक कहानी सुनाता हूँ।

<happy> एक समय की बात है, एक बहादुर सिपाही रहता था।

<sad> वह घने जंगल में रास्ता भटक गया।

<confused> वह कहाँ था? अब उसे क्या करना चाहिए?

<angry> अचानक एक अजगर सामने आ गया!

<rq> क्या वह बच पाएगा?
```

> **नोट:** ऊपर की स्क्रिप्ट सिर्फ़ फ़ॉर्मैट समझाने के लिए है। Gentle API मूल रूप से अंग्रेज़ी के लिए बना है, इसलिए हिन्दी ऑडियो का लिप-सिंक अलाइनमेंट सीधे काम नहीं करेगा। हिन्दी के लिए अलग अलाइनर (जैसे Montreal Forced Aligner) की ज़रूरत पड़ती है।

### ऑडियो तैयार करना

वॉइसओवर रिकॉर्ड करें:
```bash
ffmpeg -f lavfi -i sine=440:d=1 voice.wav  # उदाहरण: टेस्ट टोन बनाएँ
# या अपने माइक्रोफ़ोन/DAW से रिकॉर्ड करें
```

### वीडियो बनाना

```bash
python main.py \
  --script story.txt \
  --audio voice.wav \
  --character cary \
  --bg_music ambient.wav \
  --music_volume 0.06 \
  --output story_animation.mp4
```

इंजन ये काम करेगा:
1. स्क्रिप्ट पार्स करके साफ़ ट्रांसक्रिप्ट निकालेगा
2. Gentle API से ऑडियो अलाइन करेगा (~10–30 सेकंड)
3. एनिमेशन फ़्रेम शेड्यूल करेगा
4. मेमोरी में 30 FPS फ़्रेम रेंडर करेगा
5. ऑडियो मिक्सिंग के साथ FFmpeg को स्ट्रीम करेगा
6. फ़ाइनल MP4 वीडियो सेव करेगा

## परफ़ॉर्मेंस

### मेमोरी उपयोग

- **एसेट कैश:** ~50–100 MB (सभी PNG एक बार लोड होते हैं)
- **फ़्रेम बफ़र:** हर 10 सेकंड के वीडियो पर ~20 MB
- **कुल:** आमतौर पर ~100–150 MB

### प्रोसेसिंग समय

2 मिनट के एनिमेशन के लिए:

| चरण | समय | टिप्पणी |
|-------|------|-------|
| पार्सिंग | < 1 सेकंड | तुरंत |
| अलाइनमेंट (Gentle) | 30–60 सेकंड | Docker को नेटवर्क कॉल |
| शेड्यूलिंग | 1–2 सेकंड | शुद्ध Python |
| रेंडरिंग | 60–120 सेकंड | रियल-टाइम स्ट्रीमिंग |
| FFmpeg एनकोडिंग | 120–300 सेकंड | बिटरेट और CPU पर निर्भर |
| **कुल** | **5–8 मिनट** | ओवरहेड सहित |

### ऑप्टिमाइज़ेशन टिप्स

1. **रेज़ोल्यूशन घटाएँ:** 1920×1080 की जगह 1280×720
2. **फ़्रेम रेट घटाएँ:** 30 की जगह 24 FPS
3. **तेज़ FFmpeg प्रीसेट लें:** `fast` की जगह `faster`
4. **फ़्रेम कैशिंग बंद करें:** 50 MB RAM बचती है, गति 10% कम होती है

विवरण के लिए [कॉन्फ़िगरेशन](docs/config.md) देखें।

## टेक्निकल स्टैक

- **कोर:** Python 3.10+, NumPy, OpenCV
- **ऑडियो:** Gentle API (Docker), FFmpeg
- **डॉक्यूमेंटेशन:** MkDocs (Material थीम)

**`requirements.txt` के बाहर कोई अतिरिक्त डिपेंडेंसी नहीं** — नेटिव सबप्रोसेस इंटीग्रेशन के साथ शुद्ध Python।

## मुख्य विशेषताएँ

- 🚀 **शून्य डिस्क I/O** — फ़्रेम सीधे FFmpeg को स्ट्रीम होते हैं
- 💾 **स्मार्ट कैशिंग** — एसेट इमेज एक ही बार लोड होती हैं
- 🎬 **5× स्पीड ऑप्टिमाइज़ेशन** — इन-मेमोरी फ़्रेम डीडुप्लिकेशन
- 🎵 **नेटिव ऑडियो मिक्सिंग** — FFmpeg कॉम्प्लेक्स फ़िल्टर
- 📝 **Type-Safe API** — फ़्रोज़न dataclass और पूरे type hints
- 📚 **विस्तृत डॉक्स** — MkDocs, API रेफ़रेंस और गाइड

## समस्या-निवारण

### Gentle API कनेक्शन एरर

```
[ERROR] Failed to connect to Gentle API at http://localhost:8765
```

Gentle कंटेनर चालू करें:
```bash
docker run -d -p 8765:8765 lowerquality/gentle
docker ps  # जाँचें कि चल रहा है
```

### FFmpeg नहीं मिला

```
[ERROR] FFmpeg not found. Please install FFmpeg
```

FFmpeg इंस्टॉल करें:
```bash
brew install ffmpeg        # macOS
sudo apt-get install ffmpeg  # Ubuntu
choco install ffmpeg       # Windows
```

### ऑडियो अलाइनमेंट की दिक्कतें

इन बातों की जाँच करें:
1. ट्रांसक्रिप्ट साफ़ हो (उसमें `<emotion>` टैग न हों)
2. ऑडियो फ़ाइल वैध WAV या MP3 हो
3. Gentle कंटेनर चल रहा हो

### माउथ की पोज़िशन गलत है

`mouthCoordinates.csv` जाँचें — मान पुराने 640×360 स्पेस में होने चाहिए।  
रेंडरर 1920×1080 के लिए इन्हें अपने आप 3 गुना बड़ा कर देता है।

अधिक जानकारी के लिए [कैरेक्टर ऑनबोर्डिंग](docs/guides.md#troubleshooting) देखें।

## योगदान कैसे करें

1. रिपॉज़िटरी को Fork करें
2. फ़ीचर ब्रांच बनाएँ (`git checkout -b feature/amazing-feature`)
3. बदलाव कमिट करें (`git commit -m 'Add amazing feature'`)
4. ब्रांच को पुश करें (`git push origin feature/amazing-feature`)
5. Pull Request खोलें

## लाइसेंस

यह प्रोजेक्ट MIT लाइसेंस के तहत है — विवरण के लिए [LICENSE](LICENSE) फ़ाइल देखें।

## क्रेडिट

- **मूल सिस्टम:** [Carykh का `lazykh`](https://github.com/carykh/lazykh)
- **स्पीच अलाइनमेंट:** [Gentle](https://github.com/lowerquality/gentle) (AGPL)
- **वीडियो एनकोडिंग:** [FFmpeg](https://ffmpeg.org/) (GPL)

## सहायता

- 📖 [डॉक्यूमेंटेशन पढ़ें](docs/index.md)
- 🐛 [समस्या दर्ज करें](https://github.com/uditbaliyan/toon_toon_mosi/issues)

---

**एनिमेशन के शौकीनों और क्रिएटर्स के लिए ❤️ के साथ बनाया गया**
