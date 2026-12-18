# X(트위터) 연결하기 (약 10분)

## 1. 개발자 계정과 앱
1. https://developer.x.com 에 X 계정으로 로그인 → 개발자 포털 가입.
2. 프로젝트와 앱(App)을 만듭니다.

## 2. 쓰기 권한 켜기 (중요)
1. 앱 → **User authentication settings → Set up**.
2. App permissions 를 **Read and write** 로 고릅니다.
3. Type of App: **Web App, Automated App or Bot**. Callback URL 과 Website 칸에는 `https://example.com` 처럼 아무 주소나 넣고 저장.

## 3. 키 4개 받기
앱 → **Keys and tokens** 에서:
- **API Key** 와 **API Key Secret** (Consumer Keys → Regenerate)
- **Access Token** 과 **Access Token Secret** (Authentication Tokens → Generate)

> 2번(쓰기 권한)을 바꾼 뒤에 Access Token 을 **다시 만들어야** 쓰기가 됩니다. 순서가 바뀌면 "403 권한 없음" 이 납니다.

## 4. 프로그램에 넣기
**업로드 연결** 탭 → 키 4개를 붙여넣고 **연결 확인** → "✓ @내아이디 연결됨" 이 보이면 끝(올리기도 자동으로 켜짐).
"403" 이 나오면 2번(쓰기 권한)을 바꾼 뒤 Access Token 을 다시 만들었는지 확인하세요.

## 알아 둘 점
- X API 는 요금제에 따라 글쓰기·영상 올리기 한도가 다르고, **결제가 필요할 수 있습니다.** 개발자 포털에서 지금 요금을 확인하세요.
  "402" 오류가 나면 요금제 문제입니다.
- 영상은 140초 이하, 세로 영상도 올라갑니다.
