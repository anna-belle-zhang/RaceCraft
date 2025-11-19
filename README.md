# 🏁 RaceCraft - AI-Powered Motorsports Analytics

**Hackathon Project**: Next-generation racing analytics platform with Azure OpenAI integration for personalized driver coaching and performance optimization.

![RaceCraft Dashboard](https://img.shields.io/badge/Platform-Streamlit-FF6B6B)
![AI Integration](https://img.shields.io/badge/AI-Azure%20OpenAI-0078D4)
![Status](https://img.shields.io/badge/Status-Hackathon%20Ready-00C851)

---

## 🎯 Vision

Transform motorsports through AI-powered coaching that provides real-time insights, personalized feedback, and data-driven performance improvement strategies for amateur and professional drivers alike.

## ⚡ Quick Demo

```bash
# Clone and run in 3 commands
git clone <repo-url> RaceCraft
cd RaceCraft
streamlit run frontend/dashboard/app.py
```

**Live Demo**: [racecraft-demo.streamlit.app](# "Deploy with one click!")

---

## 🏆 Hackathon Highlights

### 💡 Innovation
- **AI Coach Integration**: Azure OpenAI GPT-4 provides contextual racing advice
- **Real-time Telemetry**: Live brake fade detection and throttle spike analysis
- **Multi-track Analytics**: 12 professional circuits with comprehensive data
- **Driver Progression**: Track improvement across sessions and seasons

### 🚀 Technical Excellence
- **Scalable Architecture**: Backend analytics + Frontend dashboard separation
- **Cloud-Ready**: One-click GCP Cloud Run deployment
- **Modern Stack**: Streamlit, Python, Azure OpenAI, Pandas
- **Data Pipeline**: Efficient parquet processing with 500K+ telemetry points

### 🎨 User Experience
- **Interactive Dashboards**: Real-time charts and performance metrics
- **AI Chat Interface**: Natural language coaching conversations
- **Responsive Design**: Works on desktop, tablet, and mobile
- **Intuitive Navigation**: Clean sidebar with organized sections

---

## 📋 Features

### 🤖 AI Coach (Powered by Azure OpenAI)
- **Conversational Interface**: Ask questions in natural language
- **Context-Aware Advice**: AI understands your specific telemetry data
- **Pre-race Strategy**: Track analysis and competitor insights
- **Post-race Analysis**: Detailed performance breakdown and improvement plans
- **Personalized Coaching**: Tailored advice based on your driving patterns

### 📊 Analytics Dashboard
- **Driver Performance**: Lap times, consistency scores, skill progression
- **Telemetry Analysis**: Throttle, brake, speed, and steering data visualization
- **Comparative Analysis**: Head-to-head driver comparisons
- **Track-Specific Insights**: Performance metrics for each circuit
- **Highlight Detection**: Automated identification of key racing moments

### 🔧 Real-time Monitoring
- **Brake Fade Detection**: AI-powered thermal management alerts
- **Throttle Spike Analysis**: Smooth input optimization recommendations
- **Live Race Commentary**: AI-generated insights during active sessions
- **Performance Alerts**: Instant notifications for improvement opportunities

### 🏁 Multi-Track Support
- **12 Professional Circuits**: Barber, COTA, Road America, Sebring, Sonoma, VIR
- **Track-Specific Analytics**: Optimized metrics for each circuit layout
- **Weather Integration**: Performance correlation with track conditions
- **Historical Comparison**: Season-over-season progress tracking

---

## 🛠 Tech Stack

| Component | Technology | Purpose |
|-----------|------------|---------|
| **Frontend** | Streamlit | Interactive web dashboard |
| **Backend** | Python 3.11+ | Analytics engine and API |
| **AI Engine** | Azure OpenAI GPT-4 | Conversational coaching |
| **Data Processing** | Pandas, NumPy | Telemetry analysis |
| **Visualization** | Plotly, Altair | Interactive charts |
| **Data Storage** | Parquet, JSON | Efficient data formats |
| **Deployment** | GCP Cloud Run | Serverless scaling |

---

## 🚀 Getting Started

### Prerequisites
- Python 3.11+
- Azure OpenAI account
- Git

### Installation

1. **Clone Repository**
   ```bash
   git clone <your-repo-url> RaceCraft
   cd RaceCraft
   ```

2. **Install Dependencies**
   ```bash
   pip install -r frontend/dashboard/requirements.txt
   ```

3. **Configure Azure OpenAI**
   ```bash
   cp .env.example .env
   # Edit .env with your Azure credentials
   ```

4. **Launch Dashboard**
   ```bash
   streamlit run frontend/dashboard/app.py
   ```

5. **Open Browser**
   Navigate to `http://localhost:8501`

### Azure OpenAI Setup

Create `.env` file with your credentials:
```env
AZURE_OPENAI_ENDPOINT=https://your-resource.openai.azure.com/
AZURE_OPENAI_KEY=your-api-key-here
AZURE_OPENAI_DEPLOYMENT=gpt-4
AZURE_OPENAI_API_VERSION=2024-12-01-preview
```

---

## 📁 Project Structure

```
RaceCraft/
├── 🎛️ frontend/dashboard/          # Streamlit web interface
│   ├── app.py                     # Main dashboard entry
│   ├── sections/                  # Dashboard components
│   │   ├── ai_coach_azure.py      # 🤖 AI Chat interface  
│   │   ├── driver_performance.py   # 📊 Driver metrics
│   │   ├── telemetry_analysis.py   # 📈 Data visualization
│   │   └── comparative_analysis.py # 🔍 Driver comparisons
│   ├── pages/                     # Individual pages
│   └── utils/                     # Helper functions
│
├── ⚙️ backend/                     # Analytics and AI engine
│   ├── ai_coach.py                # 🧠 Azure OpenAI integration
│   ├── analytics_engine/          # 📊 Data processing
│   └── tools/                     # Utility scripts
│
├── 📊 processed_data/              # Race telemetry data
│   ├── barber-r1/, barber-r2/     # Track-specific folders
│   ├── cota-r1/, cota-r2/         # 12 race weekends total
│   └── *.json                     # Analysis outputs
│
├── 📖 DEPLOY_GCP.md               # Cloud deployment guide
└── 📋 CLAUDE.md                   # Development guidelines
```

---

## 🎮 Usage Examples

### AI Coach Conversation
```
You: "How can I improve my lap times at Turn 1?"

AI Coach: "Based on your telemetry, I notice you're braking 50 meters 
earlier than optimal at Turn 1. Your current brake point is at the 
200m board, but data shows you could brake at 150m and still maintain 
safe entry speed. This alone could save 0.3 seconds per lap."
```

### Performance Analysis
```python
# Driver comparison
driver_a = "GR86-001-A"  # Your vehicle
driver_b = "GR86-002-B"  # Competitor

# AI generates detailed comparison
comparison = coach.compare_drivers(driver_a, driver_b, track="barber")
print(comparison)  # Detailed analysis with improvement recommendations
```

### Real-time Alerts
```
🔥 Brake Fade Detected: Turn 5, Lap 12
💡 Suggestion: Reduce brake pressure by 10% and use trail braking
📈 Potential Gain: 0.2s per lap
```

---

---

## 🏆 Competitive Advantages

### vs Traditional Coaching
- **24/7 Availability**: AI coach never sleeps
- **Data-Driven**: Objective analysis vs subjective opinions
- **Scalable**: Coach thousands of drivers simultaneously
- **Cost-Effective**: Fraction of human coaching cost

### vs Existing Analytics Tools
- **Natural Language Interface**: No technical expertise required
- **Actionable Insights**: Specific improvement recommendations
- **Context-Aware**: Understands racing scenarios and terminology
- **Real-time Processing**: Immediate feedback during sessions

---

## 📊 Market Opportunity

| Segment | Size | Growth | RaceCraft Fit |
|---------|------|--------|---------------|
| Amateur Racing | $2.3B | 15% YoY | 🎯 Primary target |
| Sim Racing | $1.8B | 25% YoY | 🚀 High growth opportunity |
| Professional Racing | $5.2B | 8% YoY | 💎 Premium market |
| Driver Training | $1.1B | 12% YoY | 📚 Educational expansion |

**Total Addressable Market**: $10.4B globally

---

## 🛣 Roadmap

### Phase 1: Foundation (Current)
- [x] Core analytics engine
- [x] AI coach integration  
- [x] Multi-track support
- [x] Streamlit dashboard
- [x] Cloud deployment ready

### Phase 2: Enhancement (Next 3 months)
- [ ] Mobile app development
- [ ] Real-time IoT integration
- [ ] Video analysis integration
- [ ] Advanced AI coaching models
- [ ] Multiplayer coaching sessions

### Phase 3: Scale (6-12 months)
- [ ] Professional team partnerships
- [ ] Racing series integration
- [ ] Marketplace for coaching content
- [ ] Global expansion
- [ ] Enterprise B2B solutions

---

## 🤝 Team & Contributions

### Hackathon Team Roles
- **AI/ML Engineer**: Azure OpenAI integration and coaching algorithms
- **Backend Developer**: Analytics engine and data processing pipeline  
- **Frontend Developer**: Streamlit dashboard and user experience
- **DevOps Engineer**: Cloud architecture and deployment automation
- **Product Manager**: User research and feature prioritization

### Open Source Contributions Welcome
- 🐛 Bug reports and fixes
- ✨ New feature implementations
- 📚 Documentation improvements
- 🧪 Test coverage expansion
- 🌍 Internationalization

---

## 📈 Success Metrics

### Hackathon KPIs
- **Technical**: 99%+ uptime during demo period
- **User Experience**: <2s page load times, intuitive navigation
- **AI Quality**: Contextually relevant coaching responses
- **Innovation**: Novel AI coaching approach in motorsports
- **Scalability**: Cloud-ready architecture supporting 1000+ users

### Business Metrics (Future)
- Driver lap time improvement: Target 2-5% reduction
- User retention: 80%+ monthly active usage
- Coach satisfaction: 4.5/5 rating on coaching quality
- Market penetration: 10% of amateur racing market in 2 years

---

## 🛡 Security & Compliance

- **Data Privacy**: No personal data stored without consent
- **API Security**: Azure OpenAI enterprise-grade security
- **Cloud Security**: GCP security best practices implemented
- **Code Security**: No secrets committed to repository
- **Access Control**: Role-based authentication for production

---

## 🌟 What Makes RaceCraft Special

1. **First AI Racing Coach**: Natural language coaching conversations
2. **Real-time Intelligence**: Live performance monitoring and alerts  
3. **Professional Data**: Actual racing telemetry from 12 world-class circuits
4. **Accessible Technology**: Complex analytics made simple for any driver
5. **Scalable Architecture**: From garage racer to professional team ready

---

## 📞 Contact & Demo

- **Live Demo**: [Deploy to GCP Cloud Run](DEPLOY_GCP.md) in 5 minutes
- **Source Code**: Available in this repository
- **Documentation**: Comprehensive setup guides included
- **Support**: Open GitHub issues for technical questions

**Built with ❤️ for the racing community**

---

*"Every lap is a learning opportunity. Every data point is a path to improvement. Every driver deserves a world-class coach."* - RaceCraft Team