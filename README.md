# Analiza altów

Strona z analizą altcoinów i dziennikiem wyników na papierze. GitHub Actions odświeża ją co 4 godziny.

- Kierunek każdej pary bierze się z tego, co częściej działo się po podobnych wykresach. Tygodniówka BTC decyduje przy remisie albo gdy podobnych jest mniej niż 20.
- Program tylko czyta publiczne ceny BingX i Binance. Nie składa zleceń i nie używa żadnych kluczy.
- Wyniki są zapisywane w `dziennik.json`.

To analiza informacyjna, nie porada inwestycyjna.
