# Easy Terrain Analysis 사용법

QGIS에서 등고선 또는 표고점 자료를 이용해 표고/경사 분석용 10m 폴리곤 레이어를 만드는 Processing 스크립트입니다.

## 1. 스크립트 추가

1. QGIS를 실행합니다.
2. 상단 메뉴에서 `Processing` > `Toolbox`를 엽니다.
3. Processing Toolbox에서 `Scripts`를 우클릭합니다.
4. `Add Script to Toolbox...`를 선택합니다.
5. `easy_terrain_analysis.py` 파일을 선택합니다.
6. Toolbox의 `Easy terrain analysis` 그룹에서 `Easy terrain analysis - elevation/slope MVP`를 실행합니다.

## 2. 입력 자료

필수 입력:

- `Site boundary layer`: 대상지 경계 폴리곤
- `Contour line layer` 또는 `Elevation point layer` 중 하나 이상
- 등고선/표고점의 표고값 필드

주의사항:

- 모든 입력 레이어는 미터 단위 투영좌표계여야 합니다.
- 표고값 필드는 숫자형이어야 합니다.
- 경위도 좌표계(EPSG:4326 등)는 사용하지 마세요.

## 3. 주요 설정

- `Pixel size`: 기본값 10m
- `Display buffer distance`: 기본값 300m
- `Class count`: 기본값 6급간
- `Interpolation method`: 기본값 TIN

분석 범위는 대상지 경계에 버퍼를 적용한 뒤, 그 범위를 포함하는 직사각형 영역으로 생성됩니다.

## 4. 출력 결과

- `Display DEM`: 보간된 DEM 래스터
- `Elevation class polygons`: 표시 범위 전체의 표고 10m 폴리곤
- `Elevation site only`: 대상지 경계로 잘린 표고 폴리곤
- `Slope class polygons`: 표시 범위 전체의 경사 10m 폴리곤
- `Slope site only`: 대상지 경계로 잘린 경사 폴리곤

각 폴리곤 레이어에는 다음 필드가 포함됩니다.

- `class`: 1~6 급간 번호
- `value`: 표고 또는 경사 원값
- `min_val`: 해당 급간의 하한값
- `max_val`: 해당 급간의 상한값
- `label`: 범례용 급간 문자열

## 5. 심볼

스크립트 실행 후 출력 벡터 레이어에는 `value` 필드 기준 단계구분 심볼이 자동 적용됩니다.

- 표고 레이어: Greens 계열
- 경사 레이어: YlOrBr 계열
- 급간 수: 6개

만약 심볼이 자동 적용되지 않으면 레이어 속성에서 직접 설정할 수 있습니다.

1. 레이어 우클릭 > `Properties`
2. `Symbology`
3. `Graduated`
4. `Value`: `value`
5. `Classes`: 6
6. 표고는 Greens, 경사는 YlOrBr 색상표 선택

## 6. 배포 방법

다른 컴퓨터에서는 아래 두 파일을 함께 전달하면 됩니다.

- `easy_terrain_analysis.py`
- `easy_terrain_analysis_README.md`

QGIS 3.34 계열에서 사용하는 것을 권장합니다.
