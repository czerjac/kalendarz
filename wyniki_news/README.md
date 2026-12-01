# Wyniki i newsy — PLT + Cuply + Kluby.org + PZT TOP

Osobny dodatek do istniejącego kalendarza. Nie zmienia jego wtyczki, zbierania danych ani archiwum. Czyta kalendarz i archiwum, zapisuje wyłącznie `data/wyniki_news/`.

## Zakres

- Turnieje PLT, Cuply, Kluby.org i PZT TOP zakończone **po 1 lipca 2026**, przed dniem pobrania. Jeden turniej źródłowy = jeden zwykły wpis WordPress.
- Neutralny wstęp, zwycięzca finału gdy istnieje jeden potwierdzony finał, listy meczów według faz, wyniki A:B, link do źródła. Bez dopisywania relacji z przebiegu spotkań.
- Dane sportowe: nazwiska, identyfikatory zawodników/par, wyniki, faza, kategoria źródłowa i turniej. Profile kontaktowe nie są zapisywane.
- **PLT**: publiczne dane wynikowe pobierane przez istniejący adapter PLT.
- **Cuply**: publiczny komponent Livewire obsługiwany zwykłymi żądaniami HTTP; produkcyjny kolektor nie wymaga Playwrighta ani Chromium. Adapter obsługuje singiel/debel, grupy + play-off, super tie-breaki i walkowery.
- **Kluby.org**: serwerowo renderowane strony `/mecze` i `/kolejnosc`, pobierane przez `requests` + BeautifulSoup. Adapter obsługuje singiel, debel/mikst, grupy + play-off, wiele drabinek oraz weryfikację finału z klasyfikacją końcową.
- **PZT TOP**: publiczne `TournamentMatchesPlay.aspx`, `TournamentMatches.aspx?QS=...` i `TournamentTabResults.aspx`. Adapter zachowuje `EventID` i **rodzaj drabinki**: główna (`Level=M`) albo pocieszenia (`Level=C`), obsługuje singiel/debel, grupy, BYE, walkowery, krecze i super tie-breaki. Wyniki i finały tych drabinek nie są mieszane: news pokazuje główną część na początku i pocieszenie w osobnym dodatku na końcu. `final_id` i nazwisko zwycięzcy newsa mogą pochodzić wyłącznie z turnieju głównego. Każdy mecz PZT ma pole `drabinka = glowna | pocieszenia | nieustalona`; nieustalony rodzaj blokuje automatyczne zatwierdzenie newsa. **Turniej pocieszenia nie dostarcza punktów GP Tour**, a przyszły etap T-083/T-084 w TenisOne musi jawnie wykluczać takie mecze przy wyliczaniu występów, zwycięstw i miejsc punktowych. Dane nadal pozostają w RAW do celów informacyjnych.
- PZT TOP i Kluby.org mogą publikować kilka konkurencji w jednym turnieju. Wszystkie mecze są pobierane i zachowują kategorię źródłową, ale turniej wielokategoriowy pozostaje szkicem do kontroli redakcyjnej, ponieważ obecny model newsa ma tylko jeden główny `final_id`.
- Niepełne lub sprzeczne dane blokują automatyczną publikację: wpis pozostaje szkicem. Nie jest to gwarancja poprawności samego źródła.
- Adaptery nie scalają automatycznie tożsamości zawodników ani turniejów pomiędzy serwisami.

## Jednorazowy odczyt MP TOP PZT 2026 dla GP Tour (bez zmian kalendarza)

Kwietniowe **Kozerki (27.03–02.04.2026)** wypadają przed zwykłym progiem 1 lipca 2026 r.; **Gdynia (08–14.08.2026)** jest poza bieżącym siedmiodniowym oknem. Obie imprezy istnieją w `data/wyniki_news/stan.json` pod `known`, lecz w odczycie z 20.11.2026 nie mają odpowiednich rekordów pod `results`. **Metadane to nie pobrane drabinki.**

Dodatkowy, WYŁĄCZNIE RĘCZNY moduł `wyniki_news.pzt_mp_2026_backfill` używa istniejącego parsera `pzt.fetch()`. Domyślnie wykonuje tylko lokalny podgląd **bez sieci i zapisów**:

```bash
python -m wyniki_news.pzt_mp_2026_backfill --archive data/wyniki_news/stan.json
```

Po sprawdzeniu warunków dostępu do źródła i uprawnień do wykorzystania wyników, jednorazowy odczyt (wyłącznie po świadomej decyzji operatora) można przeprowadzić:

```bash
python -m wyniki_news.pzt_mp_2026_backfill --archive data/wyniki_news/stan.json --fetch --output .private_pzt_mp/review_mp_2026.json
```

Skrypt ogranicza tempo do co najmniej 1,5 s między żądaniami i najwyżej 250 żądań łącznie, identyfikuje tylko dwa oficjalne `TournamentID`, odmawia częściowego zapisu, nadpisania pliku albo obcięcia ponad 500 meczów w jednym turnieju. Wypisuje wyłącznie liczby, nie nazwiska. Paczka jest lokalna, uprawnienia pliku 600, a katalog `.private_pzt_mp/` znajduje się w `.gitignore`. Bez modyfikowania `stan.json`, `feed.json`, WordPressa, GitHub CRON lub bazy Cyber_GO.

**To nie są zatwierdzone punkty GP Tour.** Wynik PZT wielokategoryjny może pozostać `gotowy=false` w modelu newsowym mimo poprawnego pobrania meczów. Parser daje mecze, ale nie kompletną klasyfikację wszystkich miejsc; identyfikator `pzt-nazwa:...` pochodzi z nazwiska i nie wystarcza do automatycznego powiązania Player. Paczkę trzeba zaimportować jako RAW do TenisOne w kontrolowanym etapie i wykonać kontrolę Event, par, miejsc, zwycięstw na korcie, rang Gdynia R1/Kozerki R2 i mapowania, bez automatycznego publikowania.

Próba użycia skryptu nie zastępuje prawnej oceny wykorzystania zbioru wyników PZT.

---

## Harmonogram, wyników z weekendu i ręczne uruchomienie

Kolektor GitHub Actions `wyniki-newsy.yml` jest zaplanowany na **poniedziałek 05:17** (pierwsze relacje z weekendu) i **wtorek 09:17** (powtórny odczyt, nawet jeśli poniedziałkowa paczka już istnieje). **Środa 09:17** jest zapasem, gdy wtorkowy odczyt nie został uruchomiony. Czasy są w `Europe/Warsaw`; GitHub Actions nie gwarantuje punktualności, dlatego wtyczka WordPress ma także powtórne próby.

Wszystkie standardowe przebiegi pobierają turnieje z poprzedniego, zakończonego tygodnia **poniedziałek–niedziela**, a także powtarzają odczyty **niepełnych lub błędnych** danych z poprzednich 14 dni (razem okno 21 dni). Ręczne **Run workflow** na GitHubie zawsze pobiera dane ponownie. Duplikaty wpisów są blokowane identyfikatorem i fingerprintem. Dla starszych dat istnieją parametry `--date-from` / `--date-to` i `--backfill` uruchamiane osobno; przycisk panelu nie zmienia tego zakresu.

WordPress odbiera paczkę w poniedziałek od 06:30 oraz zapasowo dwa razy dziennie w poniedziałek, wtorek i środę. Wtyczka wymaga ruchu na stronie lub standardowego wywoływania WP-Cron przez hosting. Każdy automatyczny import może uzupełnić wyniki z 21 dni, ale nie nadpisze ręcznie edytowanych lub opublikowanych treści; korekty będą w metaboxie do zatwierdzenia.

### Przycisk w WordPressie

Wtyczka w wersji **0.5.0** pokazuje w menu **Narzędzia → Wyniki Tenis NET** dwa oddzielne przyciski:
1. **Uruchom pobieranie wyników na GitHubie** — wywołuje GitHub `workflow_dispatch` dla gałęzi `main`; nie importuje od razu, lecz zleca osobny proces; ma zabezpieczenia CSRF, uprawnienie `manage_options` i blokadę przypadkowego powtórzenia przez 3 minuty.
2. **Zaimportuj najnowsze wyniki z GitHuba** — pobiera ostatni przygotowany `feed.json` i sprawdza jego tygodniową datę. Nie uruchamia scraperów.

Do pierwszego przycisku trzeba jednorazowo utworzyć fine-grained GitHub PAT, ograniczony do repozytorium `czerjac/kalendarz`, z dostępem **Actions: Read and write**, i umieścić go **wyłącznie po stronie serwera WordPress**, w `wp-config.php`, np.:
```php
define('TNW_GITHUB_WORKFLOW_TOKEN', 'TUTAJ_WKLEJ_TOKEN_NA_SERWERZE');
```
Nie umieszczaj rzeczywistego tokena w repozytorium, w czacie, w treści wpisu ani w edytorze plików wtyczki. Jeśli brak tokena, wtyczka pokazuje instrukcję, a GitHub nadal można uruchomić ręcznie: https://github.com/czerjac/kalendarz/actions/workflows/wyniki-newsy.yml

GitHub na odpowiedź `workflow_dispatch` zwraca HTTP 204 — oznacza to **przyjęcie zlecenia**, nie zakończenie pobierania ani gotowe szkice. Wtyczka nie przechowuje tokena w opcjach WordPressa i nie wypisuje go w raportach.


## Instalacja

1. Zrób kopię zapasową WordPressa. Zainstaluj ZIP `tenis-net-wyniki-0.5.0.zip` przez Wtyczki → Dodaj nową → Wyślij wtyczkę; włącz. Jeśli masz wersję 0.1.0, wybierz zastąpienie aktualnej wtyczki nową wersją. Dotychczasowe zadanie tygodniowe zostanie zastąpione wersją poniedziałkową; ustawienia i wpisy pozostaną. Nie usuwaj wtyczki kalendarza.
2. Narzędzia → Wyniki Tenis NET: wybierz kategorię i autora. Pozostaw szkice oraz wyłączony odbiór automatyczny. Zapisz.
3. Importuj pierwszych 10 turniejów i sprawdź je w sekcji Wpisy → Szkice: wygląd tabel, polskie znaki, źródło i kategorię.
4. Gdy próbka jest poprawna, możesz opublikować te szkice zwykłymi narzędziami WordPressa. Zmiana trybu nie publikuje automatycznie identycznych szkiców już zaimportowanych.
5. W ustawieniach dodatku wybierz automatyczną publikację potwierdzonych wyników. Importuj kolejne partie archiwum, aż raport pokaże zero pozostałych. Niepełne i wielokategoriowe wpisy nadal zostają szkicami. Archiwalne newsy mają bieżącą datę publikacji, a termin turnieju w tytule i treści.
6. Zaznacz cotygodniowy odbiór i zapisz. Uzgodnij z hostingiem uruchamianie WordPress Cron, jeśli publikacja ma następować bez nocnego ruchu.

Ponowny import nie tworzy kopii. Opublikowanych i ręcznie poprawionych wpisów dodatek nie nadpisuje. Proponowana korekta pojawia się w edytorze wpisu w sekcji Wyniki Tenis NET; jej zastosowanie jest świadomą decyzją redaktora. Usunięte do kosza wpisy nie są odtwarzane.

Wyłączenie dodatku zatrzymuje odbiór, ale pozostawia wpisy. Nie potrzeba udostępniać hasła WordPressa ani tokena GitHuba — wtyczka pobiera publiczny plik wyników.

## Testy i granice weryfikacji

`python -m unittest discover -s tests/wyniki_news -v`

`php -l wordpress/tenis-net-wyniki/tenis-net-wyniki.php`

`php tests/wyniki_news/wordpress_import_test.php`

Testy PHP wykorzystują symulowane funkcje WordPressa; nie zastępują testu na docelowym WordPressie. Pierwsza instalacja i próbka szkiców są konieczne przed włączeniem automatycznej publikacji.

Dane: `stan.json` — stan i mecze; `feed.json` — gotowe treści; `raport.json` — kompletność i błędy. Uruchomienie: `python -m wyniki_news.build`. Zależności produkcyjne: requests 2.32.5, beautifulsoup4 4.13.5.
