Personalized Diabetes Subtype & Strategy Generator

This is a data mining project that demonstrates a novel pipeline for classifying Type 2 Diabetes (T2D) into distinct, biologically-based subtypes. It moves beyond a simple binary diagnosis ("yes/no") to provide a full, personalized health strategy report.

The system uses a Random Forest Regressor trained on a clinical symptom dataset, which has been "guided" by knowledge from genetic (GWAS) data. It translates a patient's symptoms into a "Personalized Pathway Fingerprint" and then generates a report.

The final V2 application includes:

LLM Data Extraction: Ingests PDF, TXT, or CSV clinical reports and uses the Gemini API to extract features.

Subtype Classification: Classifies patients into Low Risk, Classic Insulin-Deficient, Inflammatory-Metabolic, or General Metabolic Disruption.

Personalized Report: Generates a full report with therapeutic strategies and multi-complication risks.

LIME Explanations: Provides a "Why?" plot showing which features contributed most to the initial prediction.

Dynamic Food Log: Allows users to upload food images, which are analyzed by the Gemini Vision API for content and glycemic impact.

Trend Analysis: Tracks the patient's pathway scores over time in a Firestore database.

How to Run This Project

To run this application on your local machine, you will need a MAMP/XAMPP (PHP/Apache) server and a main Python 3 installation (like Anaconda).

1. Prerequisites

MAMP / XAMPP: A local server environment.

Python 3: The path to your main Python 3 executable (e.g., /opt/anaconda3/bin/python3) must be correctly set in the index.php file.

Google API Key: You must have your own Google API Key with the "Generative Language API" enabled.

Firebase Project: You must create a Google Firebase project with Firestore enabled.

2. Step 1: Clone or Download

Download or clone this repository and place the entire diabetes_predictor folder inside your MAMP/XAMPP htdocs directory.

3. Step 2: Install Python Libraries

The project requires several Python libraries. Navigate to the project folder in your terminal and install them using the requirements.txt file:

# Navigate to the project folder
cd /Applications/MAMP/htdocs/diabetes_predictor
# Install all required libraries
pip3 install -r requirements.txt


4. Step 3: Setup Secret Keys & Database (Crucial)

You must do this for the app to run. This project requires two secret files that are not uploaded to GitHub.

A. Google Gemini API Key:

In the diabetes_predictor folder, find the file .env.example.

Duplicate this file and rename the copy to .env.

Open the .env file with a text editor.

Paste your Google API Key into it: GEMINI_API_KEY=YOUR_ACTUAL_API_KEY_HERE

B. Firebase Database Credentials:

Go to your Firebase project console.

Go to Project Settings > Service Accounts.

Click "Generate new private key". A JSON file will download.

Rename this downloaded file to firebase_creds.json.

Move this firebase_creds.json file into the diabetes_predictor folder.

5. Step 4: (Optional) Re-Train the Model

This repository already includes the pre-trained pathway_model.pkl. To re-train it yourself (e.g., if you modify the data), run the train_model.py script from your terminal:

# From the diabetes_predictor folder
/opt/anaconda3/bin/python3 train_model.py 


(Make sure to use the correct path to your Python executable)

6. Step 5: Run the Application

Start your MAMP/XAMPP server (ensure Apache is running).

Open your browser and navigate to:
http://localhost/diabetes_predictor/index.php
(You may need to add your port, e.g., http://localhost:8888/diabetes_predictor/index.php)

You can now upload a test_patient_positive.csv or sample_report.txt to test the initial report generation.