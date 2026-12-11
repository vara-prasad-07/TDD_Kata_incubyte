from fastapi import FastAPI

app = FastAPI(title="kata_backend")


@app.get("/health")
def health_check():
    return {"status": "healthy"}

@app.post("/api/auth/register")
def public_register():
    return "registered"