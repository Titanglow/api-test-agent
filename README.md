# api-test-agent

OpenAPI 명세(`openapi.json`)를 넣으면 로컬 LLM이 정상·경계값·오류 테스트케이스를 만들고, pytest로 실행해 PASS/FAIL과 실패 원인을 리포트로 내보내는 API 테스트 에이전트입니다.

> **현재 상태: 1단계 진행 중.** 테스트 대상인 가짜 쇼핑몰 API의 정상 버전과 버그 버전까지 동작합니다. 에이전트는 아직 구현 전입니다.

## 무엇을

명세를 읽는 것부터 리포트까지를 LangGraph 흐름 하나로 처리합니다. (구현 예정)

```mermaid
flowchart LR
    A[명세 읽기] --> B[TC 생성] --> C[테스트 코드 생성] --> D{코드 검사}
    D -- 통과 --> E[실행] --> F[결과 정리]
    D -- 실패, 1회만 재생성 --> C
```

- PASS/FAIL은 실행 결과로만 정합니다. LLM은 TC·코드 작성과 실패 원인 설명만 맡습니다.
- 생성 실패, 실행 오류, 테스트 FAIL을 구분해서 표시합니다.
- LLM이 만든 코드는 localhost의 가짜 서버에만 접속할 수 있게 제한합니다.

## 왜

API 테스트는 명세에 답이 있는데도 경계값과 오류 케이스를 사람이 반복해서 작성합니다. 이 작업을 로컬 LLM에 맡겼을 때 실제로 버그를 얼마나 찾는지, 버그를 심은 서버로 측정해 확인하려고 만들었습니다.

## 결과

| 지표 | 값 |
|---|---|
| 심은 버그 발견율 | 측정 전 |
| 정상 기능 오신고율 | 측정 전 |
| 코드 생성 성공률 | 측정 전 |
| 엔드포인트 커버리지 | 측정 전 |

## 실행 방법

Python 3.11 이상이 필요합니다. 아래는 Windows PowerShell 기준입니다. `python`이 2.x로 연결된 PC가 있어 가상환경은 `py -3`(설치된 가장 최신 Python 3)로 만듭니다.

```powershell
git clone https://github.com/Titanglow/api-test-agent.git
cd api-test-agent
py -3 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt

.venv\Scripts\python -m shop_api                  # 가짜 API 서버, 정상 버전 (127.0.0.1:8000)
.venv\Scripts\python -m shop_api --bugs all       # 버그 5개를 모두 켠 버전
.venv\Scripts\python -m pytest                    # 테스트
.venv\Scripts\python -m shop_api.export_openapi   # openapi/openapi.json 다시 만들기
```

서버를 켠 뒤 <http://127.0.0.1:8000/docs>에서 API를 직접 눌러 볼 수 있고, 명세는 <http://127.0.0.1:8000/openapi.json>에서 나옵니다.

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

### 심은 버그 5개

| 이름 | 종류 | 엔드포인트 | 명세대로라면 | 버그 버전 |
|---|---|---|---|---|
| `duplicate-signup` | 오류 처리 | POST `/auth/signup` | 중복 이메일은 409 | 201 |
| `max-price-exclusive` | 경계값 | GET `/products` | `max_price`와 같은 가격도 포함 | 빠짐 |
| `cart-total-ignores-quantity` | 계산 | GET `/cart`, POST `/cart/items` | 합계는 단가 × 수량의 합 | 수량을 무시 |
| `stock-not-reduced` | 상태 변경 | POST `/orders` | 주문하면 재고 감소 | 그대로 |
| `order-visible-to-others` | 권한 | GET `/orders/{order_id}` | 남의 주문은 404 | 200으로 조회됨 |

`--bugs max-price-exclusive`처럼 이름을 주면 하나씩 켤 수 있습니다. 버그를 켜도 `openapi.json`은 정상 버전과 같으므로, 에이전트는 명세와 실제 응답의 차이로만 버그를 찾아야 합니다.

## 폴더 구조

```
api-test-agent/
├─ shop_api/    가짜 쇼핑몰 API (테스트 대상)
├─ agent/       LangGraph 에이전트 (구현 예정)
├─ openapi/     저장해 둔 명세 openapi.json (에이전트 입력)
├─ tests/       이 저장소의 pytest 테스트
└─ docs/        진행 기록
```

## 1단계 진행 상황

- [x] 가짜 쇼핑몰 API 정상 버전과 `openapi.json`
- [x] 버그 5개를 심은 버전
- [ ] 에이전트 흐름 (Mock 모드 → Ollama)
- [ ] 결과표 측정과 리포트

진행 기록: [docs/progress.md](docs/progress.md)
