# api-test-agent

OpenAPI 명세(`openapi.json`)를 넣으면 로컬 LLM이 정상·경계값·오류 테스트케이스를 만들고, pytest로 실행해 PASS/FAIL과 실패 원인을 리포트로 내보내는 API 테스트 에이전트입니다.

> **현재 상태: 1단계 완료, 2단계(화면) 동작.** 명세 읽기부터 리포트와 채점까지 동작하고, 모델을 골라 실행하고 비교하는 화면이 있습니다. 최근 측정에서 14B와 30B 모델이 심은 버그 15개 중 10개씩 찾았습니다.

## 무엇을

명세를 읽는 것부터 리포트까지를 LangGraph 흐름 하나로 처리합니다.

```mermaid
flowchart LR
    A[명세 읽기] --> B[TC 생성] --> C[테스트 코드 생성] --> D{코드 검사}
    D -- 통과 --> E[실행] --> F[결과 정리]
    D -- 실패, 1회만 재생성 --> C
```

- PASS/FAIL은 실행 결과로만 정합니다. LLM은 TC·코드 작성과 실패 원인 설명만 맡습니다.
- 생성 실패, 실행 오류, 테스트 FAIL을 구분해서 표시합니다. 결과가 기록되지 않은 테스트는 통과가 아니라 실행 오류로 셉니다.
- 기대 상태 코드와 응답 필드를 확인하는 assert가 없는 테스트는 실행하지 않고 한 번 다시 만들게 합니다.
- LLM이 만든 코드는 localhost의 가짜 서버에만 접속할 수 있게 제한합니다.

## 왜

API 테스트는 명세에 답이 있는데도 경계값과 오류 케이스를 사람이 반복해서 작성합니다. 이 작업을 로컬 LLM에 맡겼을 때 실제로 버그를 얼마나 찾는지, 버그를 심은 서버로 측정해 확인하려고 만들었습니다.

## 결과

집 PC(RTX 4080)에서 버그 15개로 잰 결과입니다(2026-12-26). 두 모델이 모두 15개 중 10개를 찾았습니다.

| 모델 | 발견율 (기본) | 발견율 (검증) | 정상 기능 오신고율 | 코드 생성 성공률 | 엔드포인트 커버리지 |
|---|---|---|---|---|---|
| qwen2.5-coder:14b | 5/10 (50%) | 5/5 (100%) | 7/65 (11%) | 66/86 (77%) | 9/9 (100%) |
| qwen3-coder:30b | 5/10 (50%) | 5/5 (100%) | 9/84 (11%) | 89/93 (96%) | 9/9 (100%) |

기본은 결과를 보면서 지시문이나 코드를 고칠 때 쓴 버그이고, 검증은 그 뒤에 새로 심은 버그입니다.

**검증 5/5를 처음 보는 버그도 다 찾는다는 뜻으로 읽으면 안 됩니다.** 모델이 만든 테스트를 본 뒤에 고른 버그라 쉬웠을 가능성이 큽니다. 하루 전에 다른 검증용 버그 5개로 쟀을 때는 14B가 2개, 30B가 1개를 찾았습니다. 같은 버그 10개끼리 비교하면 14B는 5개에서 5개로 그대로이고, 30B는 4개에서 5개로 늘었습니다.

- **잘 찾는 것:** 중복 가입, 주문 후 재고와 장바구니 변화처럼 명세에 규칙이 그대로 적힌 버그는 두 모델이 모두 찾았습니다.
- **못 찾는 것:** 실제 가격이나 남은 재고와 똑같은 값에서만 드러나는 버그, 전체 상품 수 계산 버그는 두 모델이 모두 놓쳤습니다.
- **고쳐서 나아진 것:** 30B의 실행 오류가 18개에서 5개로 줄어 판정된 테스트가 69개에서 84개로 늘었습니다. 대신 틀린 테스트도 함께 판정되면서 오신고율이 3%에서 11%로 올랐습니다.
- **원인 설명의 한계:** 테스트가 틀렸을 때도 LLM이 서버 탓으로 설명하는 일이 많습니다. 그래서 설명은 참고용으로만 보여 주고 판정에는 쓰지 않습니다.
- **작은 모델:** 앞선 비교에서 7B와 9B는 처음 심은 버그 5개를 하나도 찾지 못했습니다.

모델마다 한 번씩만 쟀고 버그 수가 적어 1개 차이는 우연일 수 있습니다. 회차별 수치와 분석은 [docs/results.md](docs/results.md)에 있습니다.

테스트는 한 번만 만들고, 같은 테스트를 정상 버전과 버그를 하나씩만 켠 버전에 돌려 채점합니다.

- **발견:** 정상 버전에서 PASS였던 테스트가 버그를 켜면 FAIL이 되는 경우
- **오신고:** 정상 버전에서 FAIL이 나는 경우. 분모는 PASS나 FAIL이 나온 테스트 수

Mock 모드는 흐름이 끝까지 이어지는지 확인하는 용도입니다. 버그를 아는 상태에서 미리 적어 둔 TC 32개를 쓰므로 아래 숫자는 성능이 아닙니다.

| Mock 모드 실행 | PASS | FAIL | 실행 오류 | 생성 실패 |
|---|---|---|---|---|
| 정상 버전 | 32 | 0 | 0 | 0 |
| 버그 15개를 모두 켠 버전 | 20 | 12 | 0 | 0 |

## 화면

실행, 결과, 비교 세 화면으로 나뉩니다. Ollama가 없으면 Mock 모드로 볼 수 있습니다.

**비교:** 모델별 지표와 버그마다 찾았는지를 나란히 봅니다. 위 측정 결과가 `results/`에 들어 있어 모델을 돌리지 않아도 볼 수 있습니다.

![비교 화면](docs/images/ui-compare.png)

**결과:** 테스트마다 실패 내용과 실제로 실행한 코드를 봅니다. 아래는 Mock 모드에서 버그 두 개를 켜고 실행한 예입니다.

![결과 화면](docs/images/ui-result.png)

## 실행 방법

Python 3.11 이상이 필요합니다. 아래는 Windows PowerShell 기준입니다. `python`이 2.x로 연결된 PC가 있어 가상환경은 `py -3`(설치된 가장 최신 Python 3)로 만듭니다.

```powershell
git clone https://github.com/Titanglow/api-test-agent.git
cd api-test-agent
py -3 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt

.venv\Scripts\python -m streamlit run ui/app.py   # 화면 (127.0.0.1:8501)

.venv\Scripts\python -m agent                     # 에이전트: 정상 버전을 테스트
.venv\Scripts\python -m agent --bugs all          # 에이전트: 버그를 모두 켠 버전을 테스트

.venv\Scripts\python -m agent --model qwen2.5-coder:14b            # Ollama 모델로 실행
.venv\Scripts\python -m agent.evaluate --model qwen2.5-coder:14b   # 심은 버그로 채점

.venv\Scripts\python -m shop_api                  # 가짜 API 서버, 정상 버전 (127.0.0.1:8000)
.venv\Scripts\python -m shop_api --bugs all       # 버그를 모두 켠 버전
.venv\Scripts\python -m pytest                    # 테스트
.venv\Scripts\python -m shop_api.export_openapi   # openapi/openapi.json 다시 만들기
```

모델을 정하지 않으면 LLM이 필요 없는 Mock 모드로 돕니다. 기본 모델은 환경 변수 `AGENT_MODEL`, Ollama 주소는 `AGENT_OLLAMA_URL`로 바꿀 수 있습니다. 모델은 `ollama pull`로 먼저 받아 두어야 합니다.

에이전트는 가짜 서버를 스스로 켜고 끄며, 결과를 `runs/날짜-시각/report.md`에 남깁니다. 같은 폴더에 생성된 코드(`generated/`), 실제로 실행한 코드(`tests/`), 로그가 함께 있습니다.

API만 따로 보려면 서버를 켠 뒤 <http://127.0.0.1:8000/docs>에서 API를 직접 눌러 볼 수 있고, 명세는 <http://127.0.0.1:8000/openapi.json>에서 나옵니다.

## 테스트 대상: 가짜 쇼핑몰 API

| 메서드 | 경로 | 기능 | 로그인 | 오류 응답 |
|---|---|---|---|---|
| POST | `/auth/signup` | 회원가입 | | 409, 422 |
| POST | `/auth/login` | 로그인 | | 401, 422 |
| GET | `/products` | 상품 목록 (검색·가격·페이지) | | 400, 422 |
| GET | `/products/{product_id}` | 상품 상세 | | 404, 422 |
| GET | `/cart` | 장바구니 조회 | 필요 | 401 |
| POST | `/cart/items` | 장바구니 추가 | 필요 | 401, 404, 409, 422 |
| DELETE | `/cart/items/{product_id}` | 장바구니 삭제 | 필요 | 401, 404, 422 |
| POST | `/orders` | 주문 | 필요 | 400, 401, 409, 422 |
| GET | `/orders/{order_id}` | 주문 조회 | 필요 | 401, 404, 422 |

회사 코드나 데이터는 쓰지 않았고, 상품과 규칙은 모두 직접 만든 것입니다.

### 심은 버그 15개

**기본 10개**는 결과를 보면서 지시문을 고칠 때 쓴 버그입니다. 뒤의 5개는 2026-12-25 측정까지 검증용이었고, 그 결과를 보고 코드를 고친 뒤 기본으로 옮겼습니다.

| 이름 | 종류 | 엔드포인트 | 명세대로라면 | 버그 버전 |
|---|---|---|---|---|
| `duplicate-signup` | 오류 처리 | POST `/auth/signup` | 중복 이메일은 409 | 201 |
| `max-price-exclusive` | 경계값 | GET `/products` | `max_price`와 같은 가격도 포함 | 빠짐 |
| `cart-total-ignores-quantity` | 계산 | GET `/cart`, POST `/cart/items` | 합계는 단가 × 수량의 합 | 수량을 무시 |
| `stock-not-reduced` | 상태 변경 | POST `/orders` | 주문하면 재고 감소 | 그대로 |
| `order-visible-to-others` | 권한 | GET `/orders/{order_id}` | 남의 주문은 404 | 200으로 조회됨 |
| `price-range-not-checked` | 오류 처리 | GET `/products` | 최저가가 최고가보다 크면 400 | 200 |
| `last-stock-rejected` | 경계값 | POST `/cart/items` | 재고와 같은 수량까지 담김 | 409 |
| `total-counts-page-only` | 계산 | GET `/products` | `total`은 전체 상품 수 | 현재 페이지의 상품 수 |
| `cart-not-cleared` | 상태 변경 | POST `/orders` | 주문하면 장바구니가 비워짐 | 그대로 |
| `wrong-password-accepted` | 권한 | POST `/auth/login` | 비밀번호가 틀리면 401 | 토큰을 줌 |

**검증 5개**는 지시문을 다 고친 뒤에 심었습니다. 기본 10개에만 맞춰진 것은 아닌지 확인하는 용도이며, 채점 결과에 발견율을 따로 표시합니다.

| 이름 | 종류 | 엔드포인트 | 명세대로라면 | 버그 버전 |
|---|---|---|---|---|
| `missing-cart-item-deleted` | 오류 처리 | DELETE `/cart/items/{product_id}` | 담기지 않은 상품이면 404 | 204 |
| `min-password-rejected` | 경계값 | POST `/auth/signup` | 비밀번호는 8자부터 가능 | 정확히 8자면 422 |
| `order-total-first-item-only` | 계산 | POST `/orders` | 합계는 모든 상품 금액의 합 | 첫 상품 금액만 |
| `cart-quantity-replaced` | 상태 변경 | POST `/cart/items` | 이미 담긴 상품이면 수량을 더함 | 새 수량으로 바뀜 |
| `cart-open-without-login` | 권한 | GET `/cart` | 토큰이 없으면 401 | 200 |

`--bugs max-price-exclusive`처럼 이름을 주면 하나씩 켤 수 있습니다. 버그를 켜도 `openapi.json`은 정상 버전과 같으므로, 에이전트는 명세와 실제 응답의 차이로만 버그를 찾아야 합니다.

## 폴더 구조

```
api-test-agent/
├─ shop_api/    가짜 쇼핑몰 API (테스트 대상)
├─ agent/       LangGraph 에이전트 (graph.py가 전체 흐름)
├─ ui/          Streamlit 화면
├─ results/     화면에서 비교할 측정 기록
├─ openapi/     저장해 둔 명세 openapi.json (에이전트 입력)
├─ tests/       이 저장소의 pytest 테스트
└─ docs/        진행 기록과 측정 기록
```

## 1단계 진행 상황

- [x] 가짜 쇼핑몰 API 정상 버전과 `openapi.json`
- [x] 버그 5개를 심은 버전
- [x] 에이전트 흐름 (Mock 모드)
- [x] Ollama 연결과 채점 도구
- [x] 첫 측정 (발견 0/5)
- [x] 생성 실패 원인을 고치고 2회차 측정 (발견 0/5, 코드 생성 성공률 96%)
- [x] 확인할 항목을 뽑아 주고 3회차 측정 (발견 0/5)
- [x] 집 PC에서 모델 4개 비교 (최고 발견 3/5)
- [x] 놓친 원인을 고치고 검증용 버그 5개 추가
- [x] 검증용 버그까지 넣어 다시 측정 (14B 5/10, 30B 4/10)

## 2단계 진행 상황

- [x] 실행·결과·비교 화면 (Streamlit)
- [x] 로그인 실행 오류의 원인을 고치고 검증용 버그 5개 새로 추가
- [x] 버그 15개로 다시 측정 (14B와 30B 모두 10/15)

진행 기록: [docs/progress.md](docs/progress.md)
