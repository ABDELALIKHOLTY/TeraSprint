import json
import os
from typing import TypedDict, Dict, Any, Optional
from langchain_openai import ChatOpenAI
from langgraph.graph import StateGraph, END
from core.config import settings
from sqlalchemy.orm import Session
from db.postgres import SessionLocal
from models.project_db import TaskDB

class GraphState(TypedDict):
    current_task: Dict[str, Any]
    user_message: str
    ai_model: str
    groq_api_key: Optional[str]
    openrouter_api_key: Optional[str]
    gemini_api_key: Optional[str]
    chat_history: list[Dict[str, Any]]
    updated_task: Optional[Dict[str, Any]]
    ai_message: Optional[str]
    error: Optional[str]

# On n'initialise plus le llm globalement, on le fera dans le node

def get_project_context():
    try:
        if os.path.exists("data/projects_db.json"):
            with open("data/projects_db.json", "r", encoding="utf-8") as f:
                db_data = json.load(f)
                if db_data.get("projects"):
                    # Récupérer le titre et les thèmes du dernier projet (pour donner du contexte)
                    last_project = db_data["projects"][-1]
                    return f"Contexte Projet Actuel : {last_project.get('project_title')}. Modélise tes réponses techniques en fonction de ce contexte."
    except Exception:
        pass
    return "Aucun contexte global trouvé."

def refine_node(state: GraphState):
    global_context = get_project_context()
    
    history_text = ""
    if state.get("chat_history"):
        history_text = "Historique de la conversation :\n"
        for msg in state["chat_history"]:
            role = "Utilisateur" if msg.get("sender") == "user" else "Toi (IA)"
            history_text += f"[{role}]: {msg.get('text')}\n"

    prompt = f"""
Tu es un Product Owner IA agissant sur un Kanban.
L'utilisateur veut modifier la tâche technique ou la User Story suivante :
{json.dumps(state['current_task'], ensure_ascii=False, indent=2)}

{global_context}

{history_text}

Demande de l'utilisateur (le message actuel) : "{state['user_message']}"

Instructions TRÈS STRICTES :
1. Tu dois analyser la demande de l'utilisateur et l'historique pour modifier la tâche EXACTEMENT comme demandé.
2. NE SUPPRIME JAMAIS la 'description' si l'utilisateur demande d'ajouter une 'subtask' (sous-tâche). La description existante doit toujours être conservée intacte à moins qu'on te demande explicitement de la modifier ou de la supprimer.
3. Ne confonds pas 'description' (le texte explicatif) et 'subtasks' (la liste de tâches).
4. Si l'utilisateur demande de traduire la tâche, traduis TOUS les champs (titre, description, sous-tâches).
5. N'ajoute JAMAIS de nouvelles sous-tâches (subtasks) à moins que l'utilisateur te le demande spécifiquement. Le tableau 'subtasks' doit rester INTACT si la demande ne le concerne pas.
6. Tu DOIS ABSOLUMENT répondre en renvoyant UN SEUL OBJET JSON VALIDE respectant EXACTEMENT la structure suivante (conserve les valeurs originales pour les champs non modifiés) :
{{
  "updated_task": {{
    "id": "...",
    "title": "...",
    "description": "...",
    "status": "...",
    "priority": "...",
    "story_points": 5,
    "us_title": "...",
    "epic_title": "...",
    "subtasks": ["..."],
    "start_date": "YYYY-MM-DDTHH:MM:SSZ",
    "end_date": "YYYY-MM-DDTHH:MM:SSZ",
    "estimated_hours": 0
  }},
  "ai_message": "Message conversationnel très court confirmant tes modifications."
}}
Si l'utilisateur demande des dates, utilise le format ISO 8601 (ex: "2026-08-04T00:00:00Z"). S'il n'y a pas de date, mets null.
Ne renvoie aucun texte en dehors de ce JSON.
"""
    
    try:
        ai_model = state.get("ai_model", "qwen2.5:14b")
        groq_api_key = state.get("groq_api_key")
        openrouter_api_key = state.get("openrouter_api_key")
        gemini_api_key = state.get("gemini_api_key")
        
        if ai_model.startswith("openrouter:"):
            base_url = "https://openrouter.ai/api/v1"
            api_key = openrouter_api_key or os.environ.get("OPENROUTER_API_KEY", "")
            if not api_key:
                raise Exception("Veuillez configurer votre clé API OpenRouter.")
            model_name = ai_model.replace("openrouter:", "")
        elif ai_model.startswith("groq:"):
            base_url = "https://api.groq.com/openai/v1"
            api_key = groq_api_key or os.environ.get("GROQ_API_KEY", "")
            if not api_key:
                raise Exception("Veuillez configurer votre clé API Groq.")
            model_name = ai_model.replace("groq:", "")
        elif ai_model.startswith("gemini:"):
            base_url = "https://generativelanguage.googleapis.com/v1beta/openai/"
            api_key = gemini_api_key or os.environ.get("GEMINI_API_KEY", "")
            if not api_key:
                raise Exception("Veuillez configurer votre clé API Gemini.")
            model_name = ai_model.replace("gemini:", "")
        else:
            model_name = ai_model
            base_url = "http://host.docker.internal:11434/v1"
            api_key = "ollama"
            
        llm = ChatOpenAI(
            model=model_name,
            openai_api_key=api_key,
            openai_api_base=base_url,
            temperature=0.1
        )
        response = llm.invoke(prompt)
        content = response.content.replace("```json", "").replace("```", "").strip()
        parsed = json.loads(content)
        return {"updated_task": parsed.get("updated_task"), "ai_message": parsed.get("ai_message"), "error": None}
    except Exception as e:
        return {"updated_task": None, "ai_message": None, "error": str(e)}



def update_db_with_task(updated_task: Dict[str, Any]):
    try:
        db = SessionLocal()
        task_id = updated_task.get("id")
        if not task_id: return
        
        db_task = db.query(TaskDB).filter(TaskDB.id == task_id).first()
        if db_task:
            if "title" in updated_task: db_task.title = updated_task["title"]
            if "description" in updated_task: db_task.description = updated_task["description"]
            if "status" in updated_task: db_task.status = updated_task["status"]
            if "priority" in updated_task: db_task.priority = updated_task["priority"]
            if "story_points" in updated_task: db_task.story_points = updated_task["story_points"]
            if "subtasks" in updated_task: 
                db_task.subtasks = updated_task["subtasks"]
                from sqlalchemy.orm.attributes import flag_modified
                flag_modified(db_task, "subtasks")
            if "estimated_hours" in updated_task: db_task.estimated_hours = updated_task["estimated_hours"]
            
            # Gestion des dates
            from dateutil import parser
            if updated_task.get("start_date"):
                try:
                    db_task.start_date = parser.parse(updated_task["start_date"])
                except Exception:
                    pass
            if updated_task.get("end_date"):
                try:
                    db_task.end_date = parser.parse(updated_task["end_date"])
                except Exception:
                    pass

            db.commit()
        db.close()
    except Exception as e:
        print(f"Erreur update_db: {e}")

# Construction du graphe (LangGraph)
workflow = StateGraph(GraphState)
workflow.add_node("refine", refine_node)
workflow.set_entry_point("refine")
workflow.add_edge("refine", END)

app_graph = workflow.compile()

async def run_negotiation_graph(user_message: str, current_task: Dict[str, Any], ai_model: str = "qwen2.5:14b", groq_api_key: str = None, openrouter_api_key: str = None, gemini_api_key: str = None, chat_history: list = None) -> Dict[str, Any]:
    if chat_history is None:
        chat_history = []
        
    initial_state = {
        "current_task": current_task, 
        "user_message": user_message,
        "ai_model": ai_model,
        "groq_api_key": groq_api_key,
        "openrouter_api_key": openrouter_api_key,
        "gemini_api_key": gemini_api_key,
        "chat_history": chat_history,
        "updated_task": None,
        "ai_message": None,
        "error": None
    }
    
    result = await app_graph.ainvoke(initial_state)
    
    if result.get("error"):
        raise Exception(result["error"])
        
    updated = result.get("updated_task")
    if updated:
        updated["id"] = current_task["id"]
        update_db_with_task(updated)
        
    return {
        "updated_task": updated,
        "ai_message": result.get("ai_message")
    }
