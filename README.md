# OZED projekt

## Príklad spustenia projektu

```bash
pip install -r requirements.txt
cp .env.example .env
ollama pull gpt-oss:20b
uvicorn app.main:app
```

Webové rozhranie: http://localhost:8000 (presmeruje na `/ui`)

Dokumentácia API: http://localhost:8000/docs

## Webové rozhranie

Rozhranie je napísané v Pythone: stránky generuje FastAPI pomocou šablón Jinja2 (`app/templates/`) a o dynamické časti sa stará knižnica HTMX (`app/static/htmx.min.js`). Netreba Node.js ani samostatný server.

- `/ui` – zoznam priestorov, vytvorenie a zmazanie priestoru.
- `/ui/spaces/{space_id}` – nahrávanie dokumentov a zoznam dokumentov v priestore. Pri každom dokumente je jeho stav, zhrnutie a kľúčové pojmy. Stav sa počas spracovania obnovuje sám. Zhrnutie aj otázky sa dajú znova vygenerovať.

HTML zhrnutie od modelu sa pred zobrazením vyčistí knižnicou `nh3`, takže sa zobrazia iba bezpečné značky.

## Nastavenia

Nastavenia sa nachádzajú v súbore `.env`, ktorý vznikne skopírovaním súboru `.env.example`. Ak premenná nie je zmenená, platí jej predvolená hodnota.

| Premenná | Predvolená hodnota | Význam |
|---|---|---|
| `LLM_NUM_CTX` | `32768` | Veľkosť kontextového okna modelu v tokenoch. Hodnota sa musí zhodovať s nastavením v Ollame. |
| `OLLAMA_URL` | `http://localhost:11434` | Adresa servera Ollama. |
| `LLM_MODEL` | `gpt-oss:20b` | Model, ktorý generuje zhrnutia a otázky. |
| `LLM_TIMEOUT` | `600` | Maximálny čas v sekundách, počas ktorého sa čaká na jednu odpoveď modelu. Po jeho uplynutí sa generovanie ukončí s chybou. |
| `QUESTIONS_COUNT` | `15` | Počet otázok, ktoré sa automaticky vygenerujú po nahratí dokumentu. |
| `MAX_UPLOAD_SIZE_MB` | `20` | Maximálna veľkosť jedného súboru v MB. Väčší súbor sa odmietne. |
| `MIN_TEXT_TOKENS` | `40` | Minimálne množstvo textu v tokenoch (1 token = 4 znaky). Dokument s kratším textom sa nespracuje. |
| `LOG_LEVEL` | `INFO` | Úroveň podrobnosti logovania: `DEBUG`, `INFO`, `WARNING` alebo `ERROR`. |

## Endpointy

### Health

- `GET /health` – overí, či aplikácia beží.

### Priestory

Priestor slúži ako priečinok, napríklad pre jeden predmet. Každý dokument patrí práve do jedného priestoru.

- `POST /spaces` – vytvorí nový priestor. Telo požiadavky: `{"name": "Matematika"}`.
- `GET /spaces` – vráti zoznam všetkých priestorov zoradený od najnovšieho.
- `GET /spaces/{space_id}` – vráti jeden priestor. Ak priestor neexistuje, vráti `404`.
- `DELETE /spaces/{space_id}` – zmaže priestor. Zmazať je možné iba prázdny priestor. Ak obsahuje dokumenty, vráti `409`.

### Dokumenty

- `POST /documents?space_id=1` – nahrá jeden alebo viac súborov (pole `files`) do zvoleného priestoru. Podporované formáty sú PDF, DOCX, TXT a PPTX. Odpoveď sa vráti okamžite (`202`) a spracovanie pokračuje na pozadí. Možné chyby:
  - `400` – nebol odoslaný žiadny súbor alebo je súbor prázdny,
  - `404` – priestor neexistuje,
  - `413` – súbor prekračuje maximálnu veľkosť,
  - `415` – formát súboru nie je podporovaný.
- `GET /documents` – vráti zoznam všetkých dokumentov zoradený od najnovšieho. Parameter `?space_id=1` obmedzí zoznam na dokumenty z daného priestoru.
- `GET /documents/{document_id}` – vráti jeden dokument vrátane jeho aktuálneho stavu. Podľa stavu je vidieť, či je spracovanie dokončené.
- `DELETE /documents/{document_id}` – zmaže dokument spolu s nahratým súborom, zhrnutiami a otázkami.
- `POST /documents/{document_id}/reprocess` – spracuje dokument znova od začiatku, teda extrakciu textu, zhrnutia aj otázky. Ak spracovanie dokumentu ešte prebieha, vráti `409`.

### Zhrnutia

- `POST /documents/{document_id}/summaries` – znova vygeneruje zhrnutia z už extrahovaného textu. Generovanie prebieha na pozadí. Vráti `409`, ak dokument ešte nemá extrahovaný text alebo ak generovanie zhrnutí už prebieha.
- `GET /documents/{document_id}/summaries` – vráti zhrnutia dokumentu zoradené od najnovšieho. Zhrnutia sú dvoch druhov:
  - `concepts` – kľúčové pojmy, termíny a definície,
  - `full` – podrobné zhrnutie celého dokumentu určené na učenie.

### Otázky

- `POST /documents/{document_id}/questions?count=10` – vygeneruje nové testové otázky. Parameter `count` je povinný a jeho hodnota musí byť aspoň 1. Nové otázky nahradia pôvodné. Ak generovanie zlyhá, pôvodné otázky sa zachovajú. Vráti `409`, ak dokument ešte nemá extrahovaný text alebo ak generovanie otázok už prebieha.
- `GET /documents/{document_id}/questions` – vráti otázky dokumentu. Každá otázka obsahuje 4 možnosti (A – D), správnu odpoveď a náročnosť (`easy`, `medium`, `hard`).

## Stavy dokumentu

Bežný priebeh spracovania:

`uploaded` → `extracting` → `extracted` → `summarising` → `generating_questions` → `ready`

| Stav | Význam |
|---|---|
| `uploaded` | Súbor je uložený a čaká na spracovanie. |
| `extracting` | Prebieha extrakcia textu zo súboru. |
| `extracted` | Text je extrahovaný a uložený v databáze. |
| `summarising` | Model generuje zhrnutia. |
| `generating_questions` | Model generuje testové otázky. |
| `ready` | Spracovanie je dokončené. Zhrnutia aj otázky sú k dispozícii. |
| `failed` | Spracovanie zlyhalo. Príčina je uvedená v poli `error`. |
| `unprocessable` | Dokument neobsahuje žiadny text alebo ho obsahuje príliš málo (pozri `MIN_TEXT_TOKENS`). Príčina je uvedená v poli `error`. |

V stavoch `uploaded`, `extracting`, `summarising` a `generating_questions` nie je možné spustiť `reprocess`.

## Kde sú dáta

Všetky dáta sa ukladajú do priečinka `storage/`:

- `storage/db/ozed.db` – SQLite databáza s priestormi, dokumentmi, extrahovaným textom, zhrnutiami a otázkami.
- `storage/uploads/` – pôvodné nahraté súbory. Každý súbor sa uloží pod náhodným názvom, prípona sa zachová. Pôvodný názov súboru je uložený v databáze.

Pri zmazaní dokumentu cez API sa z priečinka `storage/uploads/` odstráni aj jeho súbor.
