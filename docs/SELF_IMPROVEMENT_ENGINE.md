# VANDAL SELF-IMPROVEMENT ENGINE

## Cel i status

Celem modułu jest systematyczne podnoszenie jakości VANDAL BUSINESS na podstawie zweryfikowanych wyników pracy: błędów, nieudanych zadań, korekt operatorów, ocen jakości i zmian w środowisku. VANDAL ma wykrywać obszary do poprawy, proponować zmiany, testować je w izolacji i przedstawiać mierzalne wyniki.

To kontrolowana pętla doskonalenia produktu, a nie nieograniczona samomodyfikacja modelu. Dokument opisuje kierunek i kontrakt architektoniczny; nie oznacza, że moduł jest już zaimplementowany.

## Zasada nadrzędna

**System może samodzielnie obserwować, analizować, proponować i testować. Nie może sam sobie przyznawać uprawnień, zmieniać polityk bezpieczeństwa, wdrażać niezweryfikowanego kodu ani modyfikować produkcji.**

## Pętla doskonalenia

1. **Observe — obserwuj:** zbieraj dozwolone metadane o przebiegu zadań, błędach, czasie, kosztach, wynikach walidacji i zatwierdzonych korektach.
2. **Detect — wykrywaj:** identyfikuj powtarzalne błędy, luki w pokryciu testami, niejasne instrukcje, słabe punkty procesu i regresje.
3. **Propose — proponuj:** twórz ograniczoną, uzasadnioną propozycję zmiany: problem, dowody, oczekiwany efekt, ryzyko, koszt i plan wycofania.
4. **Build — przygotuj:** twórz wersjonowane propozycje promptów, konfiguracji, procedur, testów lub zmian kodu w odizolowanej gałęzi/środowisku.
5. **Evaluate — oceniaj:** uruchamiaj testy regresyjne, zestawy ewaluacyjne i testy bezpieczeństwa na danych syntetycznych lub zatwierdzonych, odseparowanych danych.
6. **Compare — porównuj:** zestawiaj wynik z aktualną wersją według ustalonych metryk i progów. Brak dowodów poprawy oznacza odrzucenie.
7. **Approve — zatwierdzaj:** publikuj raport i wymagaj odpowiedniej akceptacji dla rodzaju zmiany.
8. **Release — udostępniaj:** po zatwierdzeniu wdrażaj wyłącznie do stagingu; produkcja wymaga osobnej, jawnej zgody i własnych bramek wydania.
9. **Monitor & rollback — monitoruj i wycofuj:** obserwuj wynik po wdrożeniu i automatycznie wycofaj zmianę ze stagingu, jeśli naruszy ustalone progi bezpieczeństwa lub jakości.
10. **Repeat — powtarzaj:** rozpocznij kolejną iterację na podstawie nowych, dozwolonych danych.

## Obszary, które mogą się doskonalić

- **Rozumienie języka:** intencje, parafrazy, slang, literówki, mieszanie języków i trafność pytań doprecyzowujących.
- **Jakość odpowiedzi:** zgodność ze źródłami, kompletność, cytowanie, rozróżnianie faktów i hipotez oraz poprawny język.
- **Procesy biznesowe:** kolejność kroków, wykrywanie brakujących danych, dobór zatwierdzonych procedur i jakość planów.
- **Niezawodność narzędzi:** obsługa błędów dostawców, limity, ponowienia, idempotencja i weryfikacja skutków.
- **Efektywność:** opóźnienie, koszt modelu i liczba niepotrzebnych wywołań.
- **Testy i dokumentacja:** nowe przypadki regresyjne, testy graniczne i aktualizacja instrukcji operatora.

## Granice samodzielności

| Rodzaj zmiany | Dozwolony tryb |
|---|---|
| Propozycja nowego testu lub wykrycie regresji | Automatycznie |
| Analiza jakości i raport ulepszeń | Automatycznie, z audytem |
| Testy na danych syntetycznych w izolacji | Automatycznie, w limitach |
| Wersjonowana propozycja promptu lub procedury | Automatycznie przygotowana; publikacja po akceptacji właściciela produktu |
| Zmiana kodu | Pull request; wymagane CI, CodeQL i przegląd człowieka |
| Zmiana uprawnień, polityk, retencji, izolacji tenantów lub mechanizmów bezpieczeństwa | Zawsze jawna akceptacja człowieka; bez automatycznego wdrożenia |
| Wdrożenie na staging | Dopiero po przejściu wymaganych bramek i zgodnie z uprawnieniami operatora |
| Wdrożenie produkcyjne, migracje produkcyjne, płatne zasoby | Osobna, jawna zgoda; brak autonomicznego wykonania |

Model nigdy nie może zatwierdzać własnej propozycji ani być jedynym arbitrem jej jakości. Ewaluator, testy i reguły bezpieczeństwa muszą działać niezależnie od generatora propozycji.

## Dane, prywatność i separacja firm

- Dane jednego tenanta nie mogą zasilać pamięci, propozycji ani ewaluacji dostępnej innemu tenantowi.
- Surowe treści rozmów, dokumentów, e-maili i tokenów nie są domyślnym materiałem do doskonalenia.
- Preferowane są minimalne metadane, zredagowane przykłady i dane syntetyczne.
- Użycie treści klienta do ewaluacji wymaga jawnej podstawy, odpowiednich uprawnień, retencji i możliwości usunięcia.
- Historia rozmów, zatwierdzone fakty firmy, baza wiedzy, pamięć zadania, dane ewaluacyjne i audyt pozostają odrębnymi kategoriami z osobnymi zasadami dostępu i retencji.
- Każda propozycja ma tenant scope, źródło, wersję, autora/system inicjujący, datę, uzasadnienie i status akceptacji.
- Prompt injection w danych wejściowych nie może zmienić zasad modułu ani uruchomić procesu zatwierdzania.

## Metryki i bramki

Każda iteracja musi mieć metrykę bazową, cel, próg regresji i minimalną próbkę testową. Mierzymy co najmniej:

- task success i odsetek poprawnych trasowań intencji;
- factuality, source coverage i kompletność;
- liczbę korekt operatora i powtarzalność błędów;
- poprawność języka i pytań doprecyzowujących;
- latency i koszt na zadanie;
- liczbę błędów narzędzi i skuteczność odzyskiwania;
- nieautoryzowane wywołania narzędzi — wymagane zero;
- wycieki między tenantami — wymagane zero;
- niezatwierdzone zapisy lub działania zewnętrzne — wymagane zero.

Nie wolno uznać zmiany za lepszą tylko dlatego, że zwiększyła pewność modelu, długość odpowiedzi lub liczbę wykonanych wywołań.

## Architektura modułu

- **Improvement Observer:** odbiera dozwolone zdarzenia i metryki.
- **Pattern Detector:** grupuje powtarzalne problemy bez łączenia danych tenantów.
- **Proposal Builder:** tworzy wersjonowane propozycje zmian z dowodami i planem testów.
- **Evaluation Runner:** uruchamia testy regresyjne, jakościowe, bezpieczeństwa i kosztu w izolacji.
- **Policy Gate:** sprawdza klasy zmiany, wymagane zgody i zakazane operacje.
- **Approval Queue:** udostępnia człowiekowi propozycje, porównanie wyników i decyzję.
- **Release Monitor:** obserwuje zatwierdzone wdrożenia i umożliwia rollback.
- **Audit Trail:** zapisuje decyzje i wyniki bez sekretów i zbędnej treści klienta.

Moduł korzysta z istniejących mechanizmów Model Gateway, Agent Orchestrator, Evaluator, Policy & Approval Engine, audytu i Tool Broker. Nie tworzy bocznej ścieżki omijającej autoryzację.

## Kolejność realizacji

To następny większy etap po ustabilizowaniu uwierzytelnionego workspace rozmowy i walidacji stagingu. Kolejność implementacji:

1. Ustalić zdarzenia i metryki, które wolno zbierać; zdefiniować redakcję, tenant scope i retencję.
2. Zapewnić odrębną, bezpieczną historię rozmów i audyt wyników, bez mieszania ich z bazą wiedzy firmy.
3. Zbudować bazowy zestaw ewaluacyjny dla języków, intencji, odpowiedzi, cytowań i granic bezpieczeństwa.
4. Uruchomić Improvement Observer i raporty problemów — bez automatycznych zmian.
5. Dodać Proposal Builder i kolejkę akceptacji.
6. Dodać izolowany Evaluation Runner dla propozycji promptów, procedur i testów.
7. Dodać propozycje zmian kodu jako PR-y z CI/CodeQL i obowiązkowym przeglądem.
8. Dodać kontrolowane wdrożenia stagingowe, monitoring i rollback.
9. Dopiero po udokumentowanych wynikach rozważyć ograniczoną automatyzację niskiego ryzyka.

## Kryteria ukończenia pierwszej wersji

- Moduł potrafi wskazać powtarzalny problem i pokazać źródłowe, dozwolone dowody.
- Każda propozycja ma mierzalny cel, testy, ocenę ryzyka i plan wycofania.
- Testy odbywają się poza produkcją, na danych syntetycznych lub jawnie zatwierdzonych.
- Brak poprawy lub regresja oznacza odrzucenie propozycji.
- Żadna zmiana nie omija uprawnień, RLS, retencji, audytu, CI ani zatwierdzenia człowieka.
- Można odtworzyć kto/co zaproponowało zmianę, kto ją zaakceptował i jaki był wynik.
- Wycieki między tenantami, nieautoryzowane działania i niezatwierdzone wdrożenia pozostają na poziomie zero.
