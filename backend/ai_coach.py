"""
RaceCraft AI Coach - Azure OpenAI Integration

Key Functions:
- initialize_azure_client() - Setup Azure OpenAI connection
- RaceCraftAICoach.chat() - Single-turn conversation
- RaceCraftAICoach.chat_stream() - Streaming response
- RaceCraftAICoach.generate_pre_race_coaching() - Pre-race advice
- RaceCraftAICoach.generate_post_race_analysis() - Post-race debriefing
"""

import os
import json
from typing import Optional, Dict, List
from datetime import datetime
from openai import AzureOpenAI


# ============================================================================
# INITIALIZATION
# ============================================================================

def initialize_azure_client():
    """Initialize Azure OpenAI client from environment variables."""
    return AzureOpenAI(
        api_key=os.getenv("AZURE_OPENAI_API_KEY"),
        api_version=os.getenv("AZURE_OPENAI_API_VERSION", "2024-12-01-preview"),
        azure_endpoint=os.getenv("AZURE_OPENAI_ENDPOINT")
    )


# ============================================================================
# AI COACH CLASS
# ============================================================================

class RaceCraftAICoach:
    """AI Coach for personalized driver coaching using Azure OpenAI."""

    def __init__(self):
        """Initialize AI Coach with Azure OpenAI client."""
        self.client = initialize_azure_client()
        self.deployment_name = os.getenv("AZURE_OPENAI_DEPLOYMENT", "gpt-4.1")
        self.conversation_history: List[Dict] = []
        self.system_prompt = self._get_system_prompt()

    def _get_system_prompt(self) -> str:
        """System prompt for RaceCraft coaching."""
        return """You are RaceCraft, an expert motorsports AI coach for Toyota GR Cup Series drivers.

Your role:
1. Analyze telemetry data and driver performance
2. Identify improvement areas (throttle, braking, corner entry)
3. Provide actionable coaching advice focused on technique
4. Create personalized practice plans
5. Track progression and celebrate improvements

Style:
- Be encouraging and specific
- Focus on technique and consistency
- Use data-driven insights in human terms
- Reference specific corners or sectors
- Provide 2-3 focused practice drills
- Connect improvements to racecraft awareness"""

    # ====================================================================
    # CORE CHAT FUNCTIONS
    # ====================================================================

    def chat(self, user_message: str, driver_data: Optional[Dict] = None) -> str:
        """
        Send message and get response.

        Args:
            user_message: User's question
            driver_data: Optional driver telemetry context

        Returns:
            Coach's response
        """
        # Add driver context if provided
        if driver_data:
            context = self._format_driver_context(driver_data)
            if not any(msg.get("content", "").startswith("Context:") for msg in self.conversation_history):
                self.conversation_history.insert(0, {
                    "role": "system",
                    "content": f"Context: {context}"
                })

        # Add user message
        self.conversation_history.append({
            "role": "user",
            "content": user_message
        })

        try:
            response = self.client.chat.completions.create(
                model=self.deployment_name,
                messages=[{"role": "system", "content": self.system_prompt}] + self.conversation_history,
                temperature=0.7,
                max_tokens=1024,
                top_p=0.95,
            )

            assistant_message = response.choices[0].message.content

            # Add response to history
            self.conversation_history.append({
                "role": "assistant",
                "content": assistant_message
            })

            return assistant_message

        except Exception as e:
            error_msg = f"Error: {str(e)}"
            print(error_msg)
            return error_msg

    def chat_stream(self, user_message: str, driver_data: Optional[Dict] = None):
        """
        Stream response tokens (yields as they arrive).

        Args:
            user_message: User's question
            driver_data: Optional driver telemetry context

        Yields:
            Response tokens
        """
        # Add driver context
        if driver_data:
            context = self._format_driver_context(driver_data)
            if not any(msg.get("content", "").startswith("Context:") for msg in self.conversation_history):
                self.conversation_history.insert(0, {
                    "role": "system",
                    "content": f"Context: {context}"
                })

        # Add user message
        self.conversation_history.append({
            "role": "user",
            "content": user_message
        })

        try:
            stream = self.client.chat.completions.create(
                model=self.deployment_name,
                messages=[{"role": "system", "content": self.system_prompt}] + self.conversation_history,
                temperature=0.7,
                max_tokens=1024,
                top_p=0.95,
                stream=True,
            )

            full_response = ""
            for chunk in stream:
                if chunk.choices and len(chunk.choices) > 0:
                    if chunk.choices[0].delta.content:
                        token = chunk.choices[0].delta.content
                        full_response += token
                        yield token

            # Add to history
            self.conversation_history.append({
                "role": "assistant",
                "content": full_response
            })

        except Exception as e:
            error_msg = f"Error: {str(e)}"
            print(error_msg)
            yield error_msg

    # ====================================================================
    # SPECIALIZED COACHING FUNCTIONS
    # ====================================================================

    def generate_pre_race_coaching(self, driver_data: Dict, track_data: Dict) -> str:
        """Generate pre-race coaching advice."""
        prompt = f"""Based on driver history and {track_data.get('track_name', 'track')} characteristics:

Track Type: {track_data.get('track_type', 'Unknown')}
Key Corners: {track_data.get('key_corners', 'N/A')}
Common Issues: {track_data.get('common_issues', 'N/A')}

Driver Strengths: {driver_data.get('strengths', 'N/A')}
Driver Weaknesses: {driver_data.get('weaknesses', 'N/A')}

Create a focused pre-race plan with:
1. Key mental focus areas (2-3 items)
2. Specific corners to practice
3. Setup recommendations
4. Race strategy considerations"""

        return self.chat(prompt, driver_data)

    def generate_post_race_analysis(self, driver_data: Dict, race_summary: Dict) -> str:
        """Generate post-race coaching and improvement plan."""
        prompt = f"""Analyze this race and create improvement plan:

Race Result:
- Position: {race_summary.get('position', 'N/A')}
- Laps Completed: {race_summary.get('laps_completed', 0)}
- Fastest Lap: {race_summary.get('fastest_lap', 'N/A')} seconds
- Issues: {', '.join(race_summary.get('issues', []))}

Provide:
1. What went well
2. Top 1-2 improvement areas
3. Specific practice drills
4. Long-term skill focus"""

        return self.chat(prompt, driver_data)

    # ====================================================================
    # HELPER FUNCTIONS
    # ====================================================================

    def _format_driver_context(self, driver_data: Dict) -> str:
        """Format driver data for system context."""
        return f"""
Vehicle: {driver_data.get('vehicle_id', 'Unknown')}
Races: {driver_data.get('races_completed', 0)}
Best Lap: {driver_data.get('best_lap_time', 'N/A')}s
Consistency: {driver_data.get('consistency_score', 0):.1f}%
Throttle: {driver_data.get('throttle_mean', 0):.1f}%
Brake: {driver_data.get('brake_mean', 0):.1f}%
Issues: Brake Fade x{driver_data.get('brake_fade_count', 0)},
         Throttle Spike x{driver_data.get('throttle_spike_count', 0)},
         RPM Drop x{driver_data.get('rpm_drop_count', 0)}"""

    def clear_history(self) -> None:
        """Clear conversation history."""
        self.conversation_history = []

    def get_history(self) -> List[Dict]:
        """Get conversation history."""
        return self.conversation_history

    def save_conversation(self, filepath: str) -> None:
        """Save conversation to JSON."""
        with open(filepath, 'w') as f:
            json.dump({
                'timestamp': datetime.now().isoformat(),
                'conversation': self.conversation_history
            }, f, indent=2)

    def load_conversation(self, filepath: str) -> None:
        """Load conversation from JSON."""
        with open(filepath, 'r') as f:
            data = json.load(f)
            self.conversation_history = data.get('conversation', [])


# ============================================================================
# UTILITY FUNCTIONS
# ============================================================================

def create_coach() -> RaceCraftAICoach:
    """Create and return AI Coach instance."""
    return RaceCraftAICoach()


def get_coaching_response(user_message: str, driver_data: Optional[Dict] = None) -> str:
    """Get single coaching response (convenience function)."""
    coach = create_coach()
    return coach.chat(user_message, driver_data)


# ============================================================================
# TEST
# ============================================================================

if __name__ == "__main__":
    coach = create_coach()

    # Test data
    driver_data = {
        "vehicle_id": "GR86-001-A",
        "races_completed": 3,
        "best_lap_time": 92.45,
        "consistency_score": 78.5,
        "throttle_mean": 65.3,
        "brake_mean": 55.2,
        "brake_fade_count": 2,
        "throttle_spike_count": 3,
        "rpm_drop_count": 1,
    }

    print("Testing AI Coach...\n")
    response = coach.chat("What should I focus on?", driver_data)
    print(f"Coach: {response}\n")
