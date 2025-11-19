# RaceCraft - GCP Cloud Run Deployment Guide

Deploy RaceCraft's Streamlit dashboard to Google Cloud Platform using Cloud Run for scalable, serverless hosting.

## Prerequisites

- Google Cloud Platform account with billing enabled
- `gcloud` CLI installed and configured
- Docker installed locally
- Azure OpenAI credentials (for AI Coach functionality)

## Quick Setup

### 1. Enable Required APIs

```bash
gcloud services enable cloudbuild.googleapis.com
gcloud services enable run.googleapis.com
gcloud services enable containerregistry.googleapis.com
```

### 2. Set Environment Variables

```bash
export PROJECT_ID=your-gcp-project-id
export REGION=us-central1
export SERVICE_NAME=racecraft-dashboard
```

## Deployment Steps

### 1. Create Dockerfile

Create `Dockerfile` in the RaceCraft root:

```dockerfile
FROM python:3.11-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements and install Python dependencies
COPY frontend/dashboard/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY . .

# Expose port
EXPOSE 8080

# Set environment variables for Streamlit
ENV PORT=8080
ENV HOST=0.0.0.0

# Run the application
CMD ["streamlit", "run", "frontend/dashboard/app.py", "--server.port=8080", "--server.address=0.0.0.0", "--server.headless=true"]
```

### 2. Create .dockerignore

```dockerignore
.git
.gitignore
README.md
.env
__pycache__
.streamlit/
*.pyc
.DS_Store
```

### 3. Set Up Environment Variables

Create `env.yaml` for Cloud Run secrets:

```yaml
apiVersion: v1
kind: Secret
metadata:
  name: racecraft-env
type: Opaque
stringData:
  AZURE_OPENAI_ENDPOINT: "https://your-resource.openai.azure.com/"
  AZURE_OPENAI_KEY: "your-api-key-here"
  AZURE_OPENAI_DEPLOYMENT: "gpt-4.1"
  AZURE_OPENAI_API_VERSION: "2024-12-01-preview"
```

### 4. Build and Deploy

```bash
# Build and submit to Cloud Build
gcloud builds submit --tag gcr.io/$PROJECT_ID/$SERVICE_NAME

# Deploy to Cloud Run
gcloud run deploy $SERVICE_NAME \
  --image gcr.io/$PROJECT_ID/$SERVICE_NAME \
  --platform managed \
  --region $REGION \
  --allow-unauthenticated \
  --port 8080 \
  --memory 2Gi \
  --cpu 1 \
  --set-env-vars AZURE_OPENAI_ENDPOINT="https://your-resource.openai.azure.com/" \
  --set-env-vars AZURE_OPENAI_DEPLOYMENT="gpt-4.1" \
  --set-env-vars AZURE_OPENAI_API_VERSION="2024-12-01-preview" \
  --set-secrets AZURE_OPENAI_KEY=racecraft-env:AZURE_OPENAI_KEY
```

## Alternative: One-Command Deploy

Create `deploy.sh`:

```bash
#!/bin/bash

# Configuration
PROJECT_ID="your-gcp-project-id"
SERVICE_NAME="racecraft-dashboard"
REGION="us-central1"

# Build and deploy
gcloud builds submit --tag gcr.io/$PROJECT_ID/$SERVICE_NAME

gcloud run deploy $SERVICE_NAME \
  --image gcr.io/$PROJECT_ID/$SERVICE_NAME \
  --platform managed \
  --region $REGION \
  --allow-unauthenticated \
  --port 8080 \
  --memory 2Gi \
  --cpu 1 \
  --env-vars-file .env.yaml
```

Make executable and run:
```bash
chmod +x deploy.sh
./deploy.sh
```

## Environment Configuration

### Option 1: Direct Environment Variables

```bash
gcloud run deploy $SERVICE_NAME \
  --set-env-vars AZURE_OPENAI_ENDPOINT="https://your-endpoint.openai.azure.com/" \
  --set-env-vars AZURE_OPENAI_KEY="your-api-key" \
  --set-env-vars AZURE_OPENAI_DEPLOYMENT="gpt-4.1" \
  --set-env-vars AZURE_OPENAI_API_VERSION="2024-12-01-preview"
```

### Option 2: Using Secret Manager

```bash
# Store secrets
echo "your-api-key" | gcloud secrets create azure-openai-key --data-file=-

# Deploy with secrets
gcloud run deploy $SERVICE_NAME \
  --set-secrets AZURE_OPENAI_KEY=azure-openai-key:latest \
  --set-env-vars AZURE_OPENAI_ENDPOINT="https://your-endpoint.openai.azure.com/" \
  --set-env-vars AZURE_OPENAI_DEPLOYMENT="gpt-4.1" \
  --set-env-vars AZURE_OPENAI_API_VERSION="2024-12-01-preview"
```

## Scaling Configuration

### Auto-scaling Settings

```bash
gcloud run deploy $SERVICE_NAME \
  --min-instances 0 \
  --max-instances 10 \
  --concurrency 80 \
  --cpu-boost
```

### Resource Limits

```bash
gcloud run deploy $SERVICE_NAME \
  --memory 2Gi \
  --cpu 2 \
  --timeout 900
```

## Custom Domain Setup

### 1. Map Domain

```bash
gcloud run domain-mappings create \
  --service $SERVICE_NAME \
  --domain racecraft.yourdomain.com \
  --region $REGION
```

### 2. Configure DNS

Add the CNAME record shown in the mapping output to your DNS provider.

## Monitoring and Logs

### View Logs

```bash
gcloud logs tail "projects/$PROJECT_ID/logs/run.googleapis.com%2Frequests" \
  --filter "resource.labels.service_name=$SERVICE_NAME"
```

### Set Up Alerts

```bash
# CPU usage alert
gcloud alpha monitoring policies create --policy-from-file=cpu-alert.yaml

# Memory usage alert  
gcloud alpha monitoring policies create --policy-from-file=memory-alert.yaml
```

## Security Best Practices

### 1. Enable Authentication

```bash
gcloud run deploy $SERVICE_NAME \
  --no-allow-unauthenticated
```

### 2. Use IAM for Access Control

```bash
# Grant access to specific users
gcloud run services add-iam-policy-binding $SERVICE_NAME \
  --member="user:user@example.com" \
  --role="roles/run.invoker" \
  --region=$REGION
```

### 3. Enable VPC Connector (Optional)

```bash
# Create VPC connector
gcloud compute networks vpc-access connectors create racecraft-connector \
  --region=$REGION \
  --subnet=default \
  --subnet-project=$PROJECT_ID

# Deploy with VPC connector
gcloud run deploy $SERVICE_NAME \
  --vpc-connector racecraft-connector \
  --vpc-egress private-ranges-only
```

## CI/CD Integration

### GitHub Actions

Create `.github/workflows/deploy.yml`:

```yaml
name: Deploy to Cloud Run

on:
  push:
    branches: [ main ]

jobs:
  deploy:
    runs-on: ubuntu-latest
    steps:
    - uses: actions/checkout@v2
    
    - name: Setup Cloud SDK
      uses: google-github-actions/setup-gcloud@v0
      with:
        project_id: ${{ secrets.GCP_PROJECT_ID }}
        service_account_key: ${{ secrets.GCP_SA_KEY }}
        
    - name: Configure Docker
      run: gcloud auth configure-docker
      
    - name: Build and Deploy
      run: |
        gcloud builds submit --tag gcr.io/${{ secrets.GCP_PROJECT_ID }}/racecraft-dashboard
        gcloud run deploy racecraft-dashboard \
          --image gcr.io/${{ secrets.GCP_PROJECT_ID }}/racecraft-dashboard \
          --platform managed \
          --region us-central1 \
          --allow-unauthenticated
```

## Troubleshooting

### Common Issues

1. **Build Failures**
   ```bash
   # Check build logs
   gcloud builds log --region=$REGION $(gcloud builds list --limit=1 --format="value(ID)")
   ```

2. **Service Not Starting**
   ```bash
   # Check service logs
   gcloud logs read "projects/$PROJECT_ID/logs/run.googleapis.com%2Fstderr" \
     --filter="resource.labels.service_name=$SERVICE_NAME" \
     --limit=50
   ```

3. **Memory Issues**
   - Increase memory allocation: `--memory 4Gi`
   - Reduce concurrency: `--concurrency 20`

4. **Timeout Issues**
   - Increase timeout: `--timeout 900`
   - Check startup time in logs

### Health Checks

Add health check endpoint to your Streamlit app:

```python
import streamlit as st

@st.cache_data
def health_check():
    return {"status": "healthy", "timestamp": datetime.now()}

# Add to sidebar for testing
if st.sidebar.button("Health Check"):
    st.sidebar.json(health_check())
```

## Cost Optimization

- Use `--min-instances 0` for development
- Set appropriate `--concurrency` values (80-100)
- Use `--cpu-boost` only when needed
- Monitor usage with Cloud Monitoring

## Next Steps

1. Set up custom domain
2. Enable authentication for production
3. Configure monitoring and alerting
4. Set up CI/CD pipeline
5. Implement health checks and status endpoints

## Resources

- [Cloud Run Documentation](https://cloud.google.com/run/docs)
- [Streamlit Deployment Guide](https://docs.streamlit.io/knowledge-base/tutorials/deploy)
- [Cloud Run Pricing](https://cloud.google.com/run/pricing)

---

**Estimated Deploy Time**: 5-10 minutes  
**Monthly Cost**: $5-50 depending on usage  
**Scaling**: 0 to 1000+ concurrent users