from fastapi import FastAPI

# 创建一个应用，相当于开了一家餐厅
app = FastAPI(title="CodeCheck Agent")

# 定义一个接口：别人访问 /health 时，返回服务状态
# 公司里每个服务都有这样的「健康检查」接口，运维用它判断服务是否活着
@app.get("/health")
def health():
    return {"status": "ok"}