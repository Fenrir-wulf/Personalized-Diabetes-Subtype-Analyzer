import pandas as pd
from sklearn.ensemble import RandomForestRegressor
import joblib
import os
import traceback

print("--- Training the Pathway Prediction Model ---")

pathway_symptom_map = { # Keep knowledge base here for training logic
    'Insulin Secretion Pathway': ['Polyuria', 'Polydipsia'],
    'Inflammatory Response Pathway': ['weakness', 'Itching', 'Irritability', 'delayed healing'],
    'Glucose Metabolism Pathway': ['Polyphagia', 'sudden weight loss', 'Obesity']
}

# !!! IMPORTANT: SET THE ABSOLUTE PATH to diabetes_predictor !!!
predictor_folder_path = "/Applications/MAMP/htdocs/diabetes_predictor" # <-- REPLACE IF NEEDED

clinical_data_path = os.path.join(predictor_folder_path, 'Diabetes_data_upload.csv')
model_save_path = os.path.join(predictor_folder_path, 'pathway_model.pkl')

try:
    print(f"Loading clinical data from: {clinical_data_path}")
    if not os.path.exists(clinical_data_path):
        raise FileNotFoundError(f"Clinical data file not found at: {clinical_data_path}")
    df_clinical = pd.read_csv(clinical_data_path)

    print("Creating proxy pathway scores...")
    df_processed = df_clinical.copy()
    for col in df_processed.select_dtypes(include=['object']).columns:
        df_processed[col] = df_processed[col].fillna('No').astype(str).str.strip().str.capitalize()
        df_processed[col] = df_processed[col].map({'Yes': 1, 'No': 0, 'Positive': 1, 'Negative': 0, 'Male': 1, 'Female': 0})
        df_processed[col] = pd.to_numeric(df_processed[col], errors='coerce').fillna(0).astype(int)

    all_symptoms = [symptom for sublist in pathway_symptom_map.values() for symptom in sublist]
    for symptom in all_symptoms:
         if symptom not in df_processed.columns:
             df_processed[symptom] = 0

    for pathway, symptoms in pathway_symptom_map.items():
        valid_symptoms = [s for s in symptoms if s in df_processed.columns]
        df_processed[pathway] = df_processed[valid_symptoms].sum(axis=1) if valid_symptoms else 0

    print("Training the RandomForestRegressor model...")
    features = all_symptoms
    features_present = [f for f in features if f in df_processed.columns]
    if not features_present:
         raise ValueError("No valid feature columns found for training.")

    X = df_processed[features_present]
    y = df_processed[list(pathway_symptom_map.keys())]

    model = RandomForestRegressor(random_state=42)
    model.fit(X, y)
    print("Model training complete.")

    print(f"Saving trained model to: {model_save_path}")
    joblib.dump(model, model_save_path)
    print("Model saved successfully.")

except FileNotFoundError as e:
    print(f"Error: {e}")
except Exception as e:
    print(f"An unexpected error occurred during training: {e}")
    print(traceback.format_exc())