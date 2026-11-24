"""鎺ュ彛灞傜殑瑁呴厤鏂囦欢锛氬缓 app銆佹寕闈欐€佹枃浠躲€佹妸鎵€鏈夎矾鐢辫杩涙潵銆?

鑱岃矗鍒掑垎锛?
    api/main.py         寤?app + 鎸傞潤鎬?+ include_router锛堟湰鏂囦欢锛?
    api/deps.py         绉熸埛瑙ｆ瀽銆佸浘鐗囨牎楠屻€丼SE 鍝嶅簲澶达紙璺敱浠叡鐢級
    api/security.py     瀵嗙爜鍝堝笇 + JWT锛堝彧鏈夋帴鍙ｅ眰鐢級
    api/routes/*.py     鍚勬ā鍧楃殑瀵瑰鎺ュ彛

鍚姩鏂瑰紡锛?
    python -X utf8 -m common.main     鈫?椤圭洰鎬诲叆鍙?
"""

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from api.routes import (
    auth,
    chat,
    customer,
    feedback,
    presence,
    roleplay,
    sessions,
    system,
    trial,
    trip,
)

app = FastAPI(title="ctOS 2.0")

STATIC_DIR = Path(__file__).resolve().parent.parent / "web" / "dist"


class NoCacheStaticFiles(StaticFiles):
    """闈欐€佹枃浠讹細姣忔閮借娴忚鍣?CDN 鍥炴簮纭鏈夋病鏈夋洿鏂般€?

    涓轰粈涔堣瑕嗗啓锛?
      榛樿鐨?StaticFiles 鍙彂 ETag 鍜?Last-Modified銆侰loudflare 浼氭妸
      /static/*.css 杩欑被鏂囦欢缂撳瓨 4 灏忔椂锛坢ax-age=14400锛夛紝
      缁撴灉灏辨槸銆屼唬鐮佹敼浜嗐€佹簮绔欐槸鏂扮殑锛屼絾鐢ㄦ埛鐪嬪埌鐨勮繕鏄棫鏍峰紡銆嶁€斺€?
      鏀瑰畬鍓嶇涓婄嚎锛岀晫闈笂鍗存槸鐧藉簳榛戝瓧鐨勯粯璁ゆ寜閽€?

    杩欓噷鏄惧紡鍙?Cache-Control: no-cache锛?
      - no-cache 涓嶆槸銆屼笉缂撳瓨銆嶏紝鑰屾槸銆岀敤涔嬪墠蹇呴』鍏堥棶婧愮珯銆?
      - 閰嶅悎 ETag锛屾病鍙樺寲鏃舵簮绔欏洖 304锛屽嚑涔庝笉鑰楁祦閲忥紝閫熷害涓嶅彈褰卞搷
      - 涓€鏃︽枃浠跺彉浜嗭紝绔嬪埢鎷垮埌鏂扮増鏈?

    浠ｄ环锛氭瘡娆¤姹傚涓€娆?304 寰€杩斻€傝繖涓」鐩槸缁欎汉婕旂ず鐢ㄧ殑锛?
    鏂伴矞搴︽瘮杩欑偣寮€閿€閲嶈寰楀銆?
    """

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache, must-revalidate"
        return response


app.mount("/static", NoCacheStaticFiles(directory=STATIC_DIR), name="static")

# ---------- 璁よ瘉 ----------
# /auth/register銆?auth/login銆?auth/me
app.include_router(auth.router)

# 璁垮璐﹀彿锛歅OST /auth/trial锛堥〉闈㈤娆℃墦寮€鏃惰嚜鍔ㄥ垱寤哄苟鐧诲綍锛屽厤娉ㄥ唽锛?
# 涓嶉渶瑕佷簡灏卞垹鎺夎繖涓よ + api/routes/trial.py锛屽叾浣欎唬鐮佷笉鍙楀奖鍝?
app.include_router(trial.router)

# ---------- 涓氬姟妯″潡 ----------
app.include_router(chat.router)        # /chat銆?chat/attachment
app.include_router(trip.router)        # /trip/*锛堣矾绾垮拰鏀荤暐鐨勫惎鍔ㄩ兘璧拌繖閲岋級
app.include_router(roleplay.router)    # /roleplay/*
app.include_router(customer.router)    # /customer/*
app.include_router(sessions.router)    # /sessions

# ---------- 杈呭姪鍔熻兘 ----------
app.include_router(presence.router)    # /presence/ping銆?presence/online
app.include_router(feedback.router)    # /feedback
app.include_router(system.router)      # /notice銆?health銆?锛堥椤碉級


if __name__ == "__main__":
    # 鍚姩鍏ュ彛缁熶竴鍦?common/main.py锛岃繖閲岀洿鎺ヨ浆杩囧幓锛?
    # 鍏嶅緱涓や唤鍚姩浠ｇ爜鍚勬敼鍚勭殑銆?
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from common.main import main

    main()
