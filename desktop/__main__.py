"""python -m desktop  →  DalaCarbon AI жұмыс үстелі қосымшасы.

Сервер мекенжайы: әдепкіде http://127.0.0.1:5000 (кіру бетіндегі «сервер» батырмасынан немесе
DALACARBON_API айнымалысынан өзгертуге болады).
"""

import sys

from .app import main

if __name__ == "__main__":
    sys.exit(main())
