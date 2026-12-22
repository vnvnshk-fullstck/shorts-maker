# Shorts Maker

Перетворює текст на вертикальне відео для YouTube Shorts, Reels або TikTok. Напишіть текст, оберіть стиль, натисніть кнопку й завантажте готовий MP4.

<img src="docs/demo.gif" width="220" alt="Приклад відео: слова підсвічуються одне за одним">

![Сторінка програми](docs/page.png)

## Можливості

- Текст сам ділиться на короткі субтитри, слова підсвічуються по черзі
- Чотири стилі з анімованим фоном
- Можна додати музику або голос: MP3, WAV, M4A, OGG
- Видно, скільки відсотків відео вже готово
- Відео 1080×1920, 30 кадрів на секунду
- Працює на вашому комп'ютері, текст і файли нікуди не надсилаються

## Запуск

Потрібен Python 3.12 або новіший. FFmpeg встановиться разом із залежностями.

```bash
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m shorts
```

Сторінка відкриється в браузері: http://127.0.0.1:8010

На Linux потрібен шрифт: `sudo apt install fonts-dejavu-core`.

## Як це працює

1. `shorts/captions.py` ділить текст на субтитри й рахує, скільки секунд показувати кожне слово.
2. `shorts/render.py` малює кожен кадр через Pillow і передає його у FFmpeg, який збирає MP4.
3. `shorts/web.py` приймає текст зі сторінки, створює відео у фоні та повідомляє про готовність (FastAPI).
4. `shorts/static/index.html` — сама сторінка.

Кадри не зберігаються на диск, а одразу йдуть у FFmpeg. Малюнок із субтитром змінюється лише разом зі словом, тому між змінами програма бере готовий.

## Обмеження

- До 600 символів тексту
- Емодзі прибираються, бо їх немає у звичайних шрифтах
- Час показу слів залежить від їхньої довжини, а не від доданого голосу
- Готові відео зникають після закриття програми, тому їх треба завантажити

## Тести

```bash
pip install -r requirements-dev.txt
pytest
ruff check .
```

## In English

Shorts Maker turns text into a vertical 1080×1920 video with animated captions. It runs locally: type the text, pick a style, optionally add music and download the MP4. Built with Python, FastAPI, Pillow and FFmpeg. Run it with `pip install -r requirements.txt` and `python -m shorts`.
