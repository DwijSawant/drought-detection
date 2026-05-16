import os
import sys
import joblib
import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from typing import List, Dict, Any

app = FastAPI(
    title="Drought Detection & Climate Analysis API",
    description="FastAPI service serving pre-trained Random Forest drought model predictions and composite vulnerability analytics.",
    version="1.0.0"
)

# Enable CORS for Next.js frontend communication
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Load the trained RandomForest model
MODEL_PATH = os.path.join(os.path.dirname(__file__), "drought_model.joblib")
if not os.path.exists(MODEL_PATH):
    MODEL_PATH = os.path.join(os.path.dirname(__file__), "drought_model.pth")

try:
    model = joblib.load(MODEL_PATH)
    print(f"[SUCCESS] Pre-trained model loaded successfully from {MODEL_PATH}")
except Exception as e:
    print(f"[ERROR] Failed to load model from {MODEL_PATH}: {e}")
    model = None

class DroughtPredictionRequest(BaseModel):
    annual_rainfall: float = Field(default=75000.0, description="Summed regional annual rainfall in mm (historical range ~50,000 - 120,000)")
    state_name: str = Field(default="Bundelkhand (UP/MP)", description="Target region or state name")
    temperature_anomaly: float = Field(default=0.8, description="Temperature departure or current temperature (°C)")
    groundwater_level: float = Field(default=14.5, description="Groundwater table depth below ground level (meters)")
    spei_index: float = Field(default=-0.6, description="Standardized Precipitation Evapotranspiration Index (SPEI)")

class DroughtPredictionResponse(BaseModel):
    prediction_status: str
    is_drought: bool
    drought_risk_class: str
    drought_probability: float
    composite_vulnerability_score: float
    key_drivers: List[Dict[str, Any]]
    recommendations: List[str]
    historical_context: Dict[str, Any]

@app.get("/")
def read_root():
    return {
        "service": "Drought Detection & Climate Analysis API",
        "status": "Online",
        "model": "RandomForestClassifier (1 feature: annual_rainfall)",
        "endpoints": ["/predict", "/health", "/docs"]
    }

@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "model_loaded": model is not None,
        "model_type": str(type(model)) if model else "None"
    }

@app.post("/predict", response_model=DroughtPredictionResponse)
def predict_drought(req: DroughtPredictionRequest):
    if model is None:
        raise HTTPException(status_code=500, detail="Drought model is not loaded or available on server.")

    # 1. Model Prediction using Core Feature (annual_rainfall)
    try:
        X = [[req.annual_rainfall]]
        pred_class = int(model.predict(X)[0])
        # predict_proba returns [[prob_0, prob_1]]
        probs = model.predict_proba(X)[0]
        drought_prob = float(probs[1])
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Inference error during model execution: {str(e)}")

    # 2. Contextual & Composite Analytics
    # If user inputs raw temperature like 38.5 instead of anomaly like 1.5, calculate anomaly relative to a baseline (e.g. 35.0 C)
    actual_temp_anomaly = req.temperature_anomaly
    if actual_temp_anomaly > 15.0:
        actual_temp_anomaly = max(0.0, actual_temp_anomaly - 35.0)

    spei_factor = max(0.0, min(100.0, (-req.spei_index + 1.0) * 25.0))
    gw_factor = max(0.0, min(100.0, (req.groundwater_level - 10.0) * 4.0))
    temp_factor = max(0.0, min(100.0, actual_temp_anomaly * 20.0))
    
    composite_vulnerability = (drought_prob * 50.0) + (spei_factor * 0.25) + (gw_factor * 0.15) + (temp_factor * 0.10)
    composite_vulnerability = round(max(5.0, min(98.5, composite_vulnerability)), 1)

    # 3. Determine Risk Classification
    if drought_prob > 0.20 or composite_vulnerability > 65.0:
        is_drought = True
        risk_class = "Severe Drought Warning"
    elif drought_prob > 0.15 or composite_vulnerability > 45.0:
        is_drought = False
        risk_class = "Moderate Drought Watch"
    else:
        is_drought = False
        risk_class = "Normal / Low Risk"

    # 4. Tailored Actionable Recommendations
    if risk_class == "Severe Drought Warning":
        recs = [
            "Trigger emergency water conservation protocols & restrict groundwater extraction for non-essential use.",
            "Deploy drought-resistant crop varieties (e.g., millets, sorghum) and promote micro-irrigation (drip/sprinkler systems).",
            "Activate rural relief funds and organize cattle fodder banks across vulnerable sub-districts.",
            "Conduct satellite monitoring of surface water reservoirs to optimize canal water release schedules."
        ]
    elif risk_class == "Moderate Drought Watch":
        recs = [
            "Advise farmers on mulching and soil moisture preservation techniques to withstand prolonged dry spells.",
            "Monitor local tubewell water tables bi-weekly to detect early signs of depletion.",
            "Prepare contingency seed nurseries for delayed monsoon scenarios.",
            "Increase rainwater harvesting infrastructure maintenance across municipal and agricultural catchments."
        ]
    else:
        recs = [
            "Current rainfall patterns are sufficient to maintain healthy agricultural topsoil moisture.",
            "Continue standard seasonal planting schedules and routine surface reservoir replenishment.",
            "Encourage ongoing afforestation and watershed management programs to build long-term climate resilience."
        ]

    # 5. Key Drivers Analysis
    drivers = [
        {
            "parameter": "Annual Rainfall",
            "value": f"{req.annual_rainfall:,.1f} mm",
            "status": "Critical Deficit" if req.annual_rainfall < 70000 else ("Surplus" if req.annual_rainfall > 82500 else "Normal Baseline"),
            "impact": "High (Primary Model Driver)"
        },
        {
            "parameter": "SPEI Index",
            "value": f"{req.spei_index:+.2f}",
            "status": "Severe Deficit" if req.spei_index < -1.0 else ("Moderate Deficit" if req.spei_index < -0.5 else "Optimal"),
            "impact": "High (Evapotranspiration Stress)"
        },
        {
            "parameter": "Groundwater Depth",
            "value": f"{req.groundwater_level:.1f} m BGL",
            "status": "Deep Depletion" if req.groundwater_level > 18.0 else ("Moderate Depletion" if req.groundwater_level > 14.0 else "Stable Table"),
            "impact": "Medium (Irrigation Buffer)"
        },
        {
            "parameter": "Temperature Departure",
            "value": f"{req.temperature_anomaly:+.1f} °C",
            "status": "Elevated Heat Stress" if req.temperature_anomaly > 1.0 else "Normal Variation",
            "impact": "Medium (Surface Evaporation)"
        }
    ]

    # 6. Historical Context Simulation
    hist = {
        "region_profile": req.state_name,
        "historical_avg_rainfall": "76,450 mm (Summed District Index)",
        "drought_frequency_last_20_years": "22% (Approx. 4-5 severe drought events recorded)",
        "groundwater_trend_10_years": "Average table depth increased by 1.8 meters since 2014"
    }

    return DroughtPredictionResponse(
        prediction_status="Success",
        is_drought=is_drought,
        drought_risk_class=risk_class,
        drought_probability=round(drought_prob, 4),
        composite_vulnerability_score=composite_vulnerability,
        key_drivers=drivers,
        recommendations=recs,
        historical_context=hist
    )

if __name__ == "__main__":
    import uvicorn
    PORT = int(os.environ.get("PORT", 8000))
    print(f"[START] Starting Drought Detection FastAPI server on port {PORT}...")
    uvicorn.run("main:app", host="0.0.0.0", port=PORT, reload=True)
