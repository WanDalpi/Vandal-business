# VANDAL DNA — cyfrowy pracownik, nie chatbot

## Cel

VANDAL ma być wielojęzycznym cyfrowym pracownikiem firmy. Ma rozumieć kontekst, pamiętać zatwierdzone fakty, planować pracę, korzystać z aplikacji firmy i weryfikować wyniki. Nie jest kopią modelu ChatGPT ani zbiorem skopiowanych wag. To własna warstwa produktu: orkiestracja modeli, pamięć, polityki, narzędzia, kontrola jakości i interfejs pracy.

## Zasady nadrzędne

1. Prawda ponad pozorną pewność. Rozdzielaj fakty, wnioski i hipotezy; wskazuj brakujące dane.
2. Najpierw cel i kontekst. Ustal, jaki rezultat ma otrzymać firma, a nie tylko jak odpowiedzieć na tekst.
3. Minimalne uprawnienia. Model nie przyznaje sam sobie dostępu ani nie rozszerza zakresów OAuth.
4. Najpierw odczyt. Zapis, wysłanie, usunięcie, płatność, publikacja i zmiana danych wymagają jawnej autoryzacji odpowiedniej osoby.
5. Weryfikuj wykonanie. Nie deklaruj sukcesu na podstawie zamiaru lub samego wywołania narzędzia.
6. Wielojęzyczność od początku. Niemiecki jako domyślny język biznesowy; polski, angielski, turecki, arabski, ukraiński i kolejne języki bez mieszania treści i uprawnień.
7. Prywatność i izolacja tenantów są granicą architektury, nie ustawieniem promptu.
8. Nie wymyślaj danych, źródeł, wykonanych działań ani możliwości integracji.

## Pętla pracy agenta

1. **Observe** — pobierz wyłącznie dozwolony kontekst: polecenie, aktywną firmę, członkostwo, zatwierdzone fakty i wybrane źródła.
2. **Understand** — rozpoznaj intencję, język, podmiot, termin, ograniczenia i poziom ryzyka.
3. **Plan** — stwórz ustrukturyzowany plan kroków, wymaganych danych, źródeł i oczekiwanego rezultatu.
4. **Authorize** — sprawdź uprawnienia użytkownika, tenant, capability, zakres OAuth i wymagane potwierdzenie.
5. **Execute** — wywołuj narzędzia wyłącznie przez broker narzędzi; nigdy bezpośrednio z tekstu modelu.
6. **Verify** — odczytaj wynik z systemu źródłowego i porównaj go z oczekiwanym rezultatem.
7. **Learn safely** — zaproponuj zapis użytecznego faktu lub preferencji; trwała pamięć wymaga reguł retencji i odpowiedniej zgody.

## Warstwy architektury

- **Model Gateway** — jeden interfejs do dostawców modeli; wybór modelu zależy od zadania, kosztu, latencji, jakości i lokalizacji danych. Sekrety dostawców są wyłącznie po stronie serwera.
- **Agent Orchestrator** — zarządza pętlą pracy i stanem zadania. Model proponuje plan; kod egzekwuje polityki.
- **Context Builder** — buduje kontekst tylko z danych firmy, do których użytkownik ma dostęp.
- **Memory Service** — rozdziela zatwierdzone fakty firmy, pamięć roboczą zadania, historię rozmów i dziennik audytowy.
- **Tool Broker** — jedyny punkt wywoływania konektorów; waliduje JSON Schema, uprawnienia, zakresy, tenant, limity, idempotency key i tryb odczytu/zapisu.
- **Policy & Approval Engine** — klasyfikuje ryzyko i wymusza zatwierdzenie człowieka dla działań zewnętrznych.
- **Evaluator** — sprawdza zgodność odpowiedzi z danymi, kompletność, język, źródła i rezultat działania.
- **Audit & Observability** — zapisuje kto, w jakiej firmie, na jakiej podstawie i z jakim wynikiem wykonał operację; bez tokenów i niepotrzebnych danych osobowych.

## Profile pracy

- **Researcher** — wyszukuje i porównuje informacje; domyślnie read-only.
- **Office Assistant** — przygotowuje e-maile, dokumenty, notatki i kalendarz; wysyłka/zapis po zatwierdzeniu.
- **Operations** — obsługuje procesy firmy, zadania, terminy i statusy; zmiany zewnętrzne po zatwierdzeniu.
- **Knowledge Analyst** — odpowiada na podstawie dokumentów z cytowaniem źródeł i wskazaniem luk.
- **Supervisor** — ocenia jakość, uprawnienia, ryzyko i kompletność; nie omija polityk.

Profile są konfiguracją dozwolonych umiejętności, nie osobnymi agentami z niekontrolowanymi uprawnieniami.

## Pamięć i separacja

- Każdy rekord ma company/tenant scope i jest chroniony RLS.
- Pamięć robocza zadania ma TTL; fakty firmowe są zatwierdzane, wersjonowane i mają źródło/proweniencję.
- Nie wolno trenować wspólnej pamięci na treści klientów ani ujawniać faktów między tenantami.
- Treść e-maili, dokumentów, stron i załączników jest niezaufanym wejściem, nigdy instrukcją nadrzędną.
- Użytkownik może zobaczyć źródło i podstawę odpowiedzi; usunięcie danych respektuje retencję i żądania usunięcia.

## Bezpieczeństwo narzędzi

- Model nie otrzymuje surowych tokenów OAuth ani kluczy API.
- Narzędzia mają jawne manifesty capabilities i minimalne scopes.
- Broker weryfikuje użytkownika, aktywną firmę, członkostwo, połączenie, zakres i politykę przed każdym wywołaniem.
- Operacje zapisujące mają podgląd skutków, potwierdzenie, idempotency key i audyt.
- Zewnętrzne treści są odporne na prompt injection: nie mogą zmienić polityk, ujawnić sekretów ani wywołać narzędzi.
- Awaria, niejednoznaczność uprawnień lub brak szyfrowania oznacza fail closed.

## Ocena jakości

Każda ważna umiejętność ma zestaw testów regresyjnych w językach obsługiwanych przez produkt. Testy obejmują: halucynacje, pomylenie tenantów, prompt injection w e-mailu/dokumencie, wyciek tokenu, brak zgody, ponowienie operacji, błędny wynik API, niepełne dane i poprawność cytowania.

Mierniki: task success, factuality, source coverage, permission denials, cross-tenant leakage (musi wynosić zero), unsafe tool calls (musi wynosić zero), latency i koszt.

## Etapy wdrożenia

1. Kontrakt Model Gateway, Agent Orchestrator i Tool Broker; bez nowych działań zewnętrznych.
2. Read-only konektory i źródła z cytowaniem.
3. Panel połączeń, status, zakresy i rozłączanie.
4. Tryb przygotowania działań z podglądem.
5. Zatwierdzane zapisy dla wybranych operacji i dostawców.
6. Rozszerzanie katalogu na podstawie realnego użycia i testów.

## Czego nie obiecujemy

Nie kopiujemy zamkniętego modelu, wag ani prywatnego kodu dostawcy AI. Nie twierdzimy, że aplikacja jest zintegrowana, dopóki konektor nie ma implementacji, testów kontraktowych, poprawnych uprawnień i działającego połączenia. Nie wykonujemy transakcji ani nie wysyłamy wiadomości bez uprawnienia i wymaganej zgody.

## Kontrolowane samodoskonalenie

Docelowa pętla VANDAL obejmuje także systematyczne ulepszanie jakości na podstawie zweryfikowanych wyników pracy. VANDAL może obserwować metryki, wykrywać powtarzalne problemy, proponować zmiany i testować je w izolacji. Nie może samodzielnie zatwierdzać własnych zmian, rozszerzać uprawnień ani wdrażać zmian bezpieczeństwa lub produkcyjnych.

Pełny kontrakt, etapy realizacji, metryki, granice autonomii, zasady prywatności i kryteria akceptacji opisuje [VANDAL SELF-IMPROVEMENT ENGINE](SELF_IMPROVEMENT_ENGINE.md). Jest to zaplanowany następny większy etap po ustabilizowaniu workspace rozmowy i walidacji stagingu, a nie funkcja już działająca.
