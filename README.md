# api-test-agent

[![test](https://github.com/Titanglow/api-test-agent/actions/workflows/test.yml/badge.svg)](https://github.com/Titanglow/api-test-agent/actions/workflows/test.yml)

OpenAPI 명세(`openapi.json`)를 넣으면 로컬 LLM이 정상·경계값·오류 테스트케이스(TC)를 만들고, pytest로 실행해 PASS/FAIL과 실패 원인을 리포트로 내보내는 API 테스트 에이전트입니다.

- **버그 발견:** 일부러 심은 버그 15개 중 10개를 찾았습니다 (`qwen2.5-coder:14b`, `qwen3-coder:30b` 모두).
- **오신고:** 정상 서버에 돌렸을 때 판정된 테스트의 11%가 잘못 FAIL을 냈습니다.
- **환경:** 외부 LLM API 없이 개인 PC(RTX 4080)에서 돌고, GPU가 없으면 Mock 모드로 흐름을 볼 수 있습니다.

Python, FastAPI, LangGraph, Ollama, pytest, httpx, Streamlit을 썼습니다.

발표 자료는 [PPT](docs/api-test-agent.pptx), 문서로 정리한 것은 [Word](docs/api-test-agent.docx)에 있습니다.

![비교 화면](docs/images/ui-compare.png)

## 왜

API 테스트는 명세에 답이 있는데도 경계값과 오류 케이스를 사람이 반복해서 작성합니다. 이 작업을 로컬 LLM에 맡겼을 때 실제로 버그를 얼마나 찾는지, 버그를 심은 서버로 측정해 확인하려고 만들었습니다.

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
- 기대 상태 코드와 응답 필드를 확인하는 assert가 없는 테스트는 실행하지 않고 한 번 다시 만들게 합니다. 두 번째에도 검사에 걸리면 생성 실패로 표시합니다.
- LLM이 만든 코드는 localhost의 가짜 서버에만 접속할 수 있게 제한합니다.

**PASS/FAIL을 LLM에 묻지 않는 이유:** LLM의 판단은 틀릴 수 있어 처음부터 실행 결과로만 판정하도록 정했습니다. 실제로 마지막 측정에서 14B는 자기가 잘못 만든 테스트의 FAIL 7개 중 6개를 서버가 명세를 어겼기 때문이라고 설명하거나 의심했습니다.

## 결과

집 PC(RTX 4080)에서 버그 15개로 잰 결과입니다(2026-12-26).

| 모델 | 발견율 (기본) | 발견율 (검증) | 정상 기능 오신고율 | 코드 생성 성공률 | 엔드포인트 커버리지 |
|---|---|---|---|---|---|
| qwen2.5-coder:14b | 5/10 (50%) | 5/5 (100%) | 7/65 (11%) | 66/86 (77%) | 9/9 (100%) |
| qwen3-coder:30b | 5/10 (50%) | 5/5 (100%) | 9/84 (11%) | 89/93 (96%) | 9/9 (100%) |

- **발견:** 정상 버전에서 PASS였던 테스트가 버그를 켜면 FAIL이 되는 경우입니다. 테스트는 한 번만 만들고, 정상 버전과 버그를 하나씩만 켠 버전에 똑같이 돌립니다.
- **오신고:** 정상 버전에서 FAIL이 나는 경우입니다. 분모는 PASS나 FAIL이 나온 테스트 수입니다.
- **코드 생성 성공률:** 만든 TC 중 코드 검사를 통과해 실행까지 간 비율입니다.
- **엔드포인트 커버리지:** PASS나 FAIL이 하나라도 나온 엔드포인트의 비율입니다.
- **기본과 검증:** 기본은 결과를 보면서 지시문(프롬프트)이나 코드를 고칠 때 쓴 버그이고, 검증은 그 뒤에 새로 심은 버그입니다.

**검증 5/5를 처음 보는 버그도 다 찾는다는 뜻으로 읽으면 안 됩니다.** 모델이 만든 테스트를 본 뒤에 고른 버그라 쉬웠을 가능성이 큽니다. 하루 전에 다른 검증용 버그 5개로 쟀을 때는 14B가 2개, 30B가 1개를 찾았습니다.

- **잘 찾는 것:** 중복 가입, 주문 후 재고와 장바구니 변화처럼 명세에 규칙이 그대로 적힌 버그는 두 모델이 모두 찾았습니다.
- **못 찾는 것:** 실제 가격이나 남은 재고와 똑같은 값에서만 드러나는 버그, 전체 상품 수 계산 버그는 두 모델이 모두 놓쳤습니다.

### 0개에서 10개까지

처음에는 버그를 하나도 찾지 못했습니다. 리포트에서 원인을 찾아 고치고 다시 재는 일을 반복했습니다.

| 드러난 문제 | 바꾼 것 | 결과 |
|---|---|---|
| 허용하지 않은 import 등으로 코드 생성 성공률이 18% | 지시문을 고치고, 이미 제공하는 것을 다시 만든 부분은 자동으로 정리 | 성공률 96%, 발견은 그대로 0/5 |
| 7B 모델로는 세 번 재도 0/5 | 집 PC에서 같은 코드로 모델 4개를 비교 | 14B 3/5, 30B 2/5. 7B와 9B는 0/5 |
| 고칠 때 본 버그에만 맞춰졌을 수 있음 | 고친 뒤에 새 버그를 심어 발견율을 따로 표시 | 기본과 검증이 14B는 3/5와 2/5, 30B는 3/5와 1/5. 검증 쪽이 낮음 |
| 30B의 실행 오류 18개 중 13개가 같은 실수 | 실행 전에 걸러 다시 만들게 함 | 실행 오류 5개. 대신 틀린 테스트도 판정되어 오신고율이 3%에서 11%로 오름 |

버그가 5개, 10개, 15개로 늘었으므로 발견 개수를 그대로 이어서 비교할 수는 없습니다. 마지막 수정은 같은 버그 10개로 비교하면 14B는 5개 그대로이고, 30B는 4개에서 5개가 됐습니다. 회차별 수치와 분석은 [docs/results.md](docs/results.md), 고친 과정은 [docs/progress.md](docs/progress.md)에 있습니다.

## 한계와 다음 과제

- **측정 횟수:** 모델마다 한 번씩만 쟀습니다. 1개 차이는 우연일 수 있어 여러 번 재서 평균을 봐야 합니다.
- **검증용 버그:** 버그를 심은 사람과 지시문을 쓴 사람이 같습니다. 모델이 만든 테스트를 보지 않은 사람이 고르는 편이 낫습니다.
- **준비 과정:** 14B는 상품 목록 테스트 14개 중 12개에서 명세에 없는 상품 등록 API를 불렀고, 30B는 장바구니를 채우지 않고 주문해 주문 조회 테스트 5개가 실행 오류로 끝났습니다. 필요한 준비 요청을 명세에서 미리 뽑아 주는 것이 다음 과제입니다.
- **경계값:** 지어낸 가격으로 조회해 빈 목록만 보고 통과하는 테스트가 남아 있습니다. 결과가 비어 있으면 거르는 검사가 필요합니다.
- **코드 격리:** LLM이 실수로 외부에 접속하는 것을 막는 수준입니다. 악의적인 코드까지 막는 완전한 격리는 아닙니다.
- **적용 범위:** 직접 만든 API 하나로만 확인했습니다. 다른 명세에서도 같은 결과가 나오는지는 모릅니다.

## 화면

- **실행:** 모델과 켤 버그를 골라 돌리고, 진행 상황을 보거나 멈춥니다.
- **결과:** 테스트마다 실패 내용과 실제로 실행한 코드를 봅니다.
- **비교:** 모델별 지표와 버그마다 찾았는지를 나란히 봅니다. 측정 기록이 `results/`에 들어 있어 모델을 돌리지 않아도 볼 수 있습니다.

아래는 Mock 모드에서 버그 두 개를 켜고 실행한 결과 화면입니다.

![결과 화면](docs/images/ui-result.png)

## 실행 방법

Python 3.11 이상이 필요합니다. 아래는 Windows PowerShell 기준입니다. `python`이 2.x로 연결된 PC가 있어 가상환경은 `py -3`(설치된 가장 최신 Python 3)로 만듭니다. Linux와 macOS에서는 `.venv\Scripts\python` 자리에 `.venv/bin/python`을 씁니다.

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

코드를 올릴 때마다 GitHub Actions가 Linux와 Windows에서 저장소 테스트와 Mock 모드 실행을 확인합니다. LLM 모델의 성능 측정은 GPU가 필요해 여기에 넣지 않았습니다.

API만 따로 보려면 서버를 켠 뒤 <http://127.0.0.1:8000/docs>에서 API를 직접 눌러 볼 수 있고, 명세는 <http://127.0.0.1:8000/openapi.json>에서 나옵니다.

Mock 모드는 흐름이 끝까지 이어지는지 확인하는 용도입니다. 버그를 아는 상태에서 미리 적어 둔 TC 32개를 쓰므로 아래 숫자는 성능이 아닙니다.

| Mock 모드 실행 | PASS | FAIL | 실행 오류 | 생성 실패 |
|---|---|---|---|---|
| 정상 버전 | 32 | 0 | 0 | 0 |
| 버그 15개를 모두 켠 버전 | 20 | 12 | 0 | 0 |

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

버그를 켜도 `openapi.json`은 정상 버전과 같으므로, 에이전트는 명세와 실제 응답의 차이로만 버그를 찾아야 합니다. `--bugs max-price-exclusive`처럼 이름을 주면 원하는 버그만 켤 수 있습니다.

<details>
<summary>버그 목록 보기</summary>

**기본 10개**는 결과를 보면서 지시문이나 코드를 고칠 때 쓴 버그입니다. 뒤의 5개는 2026-12-25 측정까지 검증용이었고, 그 결과를 보고 코드를 고친 뒤 기본으로 옮겼습니다.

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

**검증 5개**는 지시문과 코드를 다 고친 뒤에 심었습니다. 기본 10개에만 맞춰진 것은 아닌지 확인하는 용도이며, 채점 결과에 발견율을 따로 표시합니다.

| 이름 | 종류 | 엔드포인트 | 명세대로라면 | 버그 버전 |
|---|---|---|---|---|
| `missing-cart-item-deleted` | 오류 처리 | DELETE `/cart/items/{product_id}` | 담기지 않은 상품이면 404 | 204 |
| `min-password-rejected` | 경계값 | POST `/auth/signup` | 비밀번호는 8자부터 가능 | 정확히 8자면 422 |
| `order-total-first-item-only` | 계산 | POST `/orders` | 합계는 모든 상품 금액의 합 | 첫 상품 금액만 |
| `cart-quantity-replaced` | 상태 변경 | POST `/cart/items` | 이미 담긴 상품이면 수량을 더함 | 새 수량으로 바뀜 |
| `cart-open-without-login` | 권한 | GET `/cart` | 토큰이 없으면 401 | 200 |

</details>

## 폴더 구조

```
api-test-agent/
├─ shop_api/    가짜 쇼핑몰 API (테스트 대상)
├─ agent/       LangGraph 에이전트 (graph.py가 전체 흐름)
├─ ui/          Streamlit 화면
├─ results/     화면에서 비교할 측정 기록
├─ openapi/     저장해 둔 명세 openapi.json (에이전트 입력)
├─ tests/       이 저장소의 pytest 테스트
└─ docs/        진행 기록, 측정 기록, 발표 자료(PPT)와 문서(Word)
```
