import json
import os
import asyncio
from datetime import datetime
from openai import OpenAI, AsyncOpenAI
from schemas.project_schemas import Backlog, BacklogOutline, TasksList

import hashlib
import aiofiles


# --- Pas de compression LLMLingua ---
def compress_text(text: str, target: int = 500) -> str:
    # Les modèles modernes (Qwen, Llama 3) gèrent de larges contextes.
    # Nous désactivons LLMLingua pour éviter l'erreur 404 sur les modèles manquants.
    return text

CACHE_DIR = "data/gptcache"
os.makedirs(CACHE_DIR, exist_ok=True)

async def get_from_cache(prompt: str, model: str):
    h = hashlib.md5((model + prompt).encode('utf-8')).hexdigest()
    cache_path = os.path.join(CACHE_DIR, f"{h}.json")
    if os.path.exists(cache_path):
        async with aiofiles.open(cache_path, 'r', encoding='utf-8') as f:
            return await f.read()
    return None

async def save_to_cache(prompt: str, model: str, response: str):
    h = hashlib.md5((model + prompt).encode('utf-8')).hexdigest()
    cache_path = os.path.join(CACHE_DIR, f"{h}.json")
    async with aiofiles.open(cache_path, 'w', encoding='utf-8') as f:
        await f.write(response)


ARCHITECTURE_PROMPT = """
Tu es un Architecte Logiciel Senior.
Ton rôle est de générer le "Rapport d'Architecture" LITTÉRAL et FACTUEL d'un projet informatique complet.
RÈGLES DE STYLE STRICTES :
1. Style Télégraphique et Neutre : Décris uniquement ce qui EST (la stack brute).
2. Pas de blabla fonctionnel : Liste littéralement les technologies et structures.
3. LANGUE CIBLE : Tu dois OBLIGATOIREMENT rédiger ce rapport dans la MÊME LANGUE que celle utilisée dans "L'idée du projet" fournie ci-dessous (ex: si l'idée est en anglais, rédige tout le rapport en anglais).

Tu dois inclure chronologiquement les parties suivantes :
1. Setup & Stack Technique : Frontend, Backend, BDD, Déploiement/DevOps.
2. Schéma Relationnel de la Base de Données : Liste explicite des Entités principales, des Tables (ex: 'users', 'orders'), des Clés Primaires, des Clés Étrangères et de leurs Relations (1-N, N-N). C'est crucial.
3. Architecture Backend & APIs : Liste des grandes familles d'API (REST/GraphQL) requises, des contrôleurs et services.
4. Architecture Frontend et Intégration : Outils UI, Sécurité (ex: JWT) et mécanismes de communication (ex: WebSockets).

L'idée du projet : {idea}

IMPORTANT : Ne renvoie PAS de JSON. Renvoie uniquement un rapport textuel formaté en Markdown très épuré.
"""

OUTLINE_PROMPT = """
Tu es un Architecte Logiciel Senior et Product Owner Agile Expert.
Ton rôle est de créer la STRUCTURE d'un Backlog Agile (Epics et User Stories) au format JSON.
Tu ne dois PAS générer les tâches techniques ici.

RÈGLE D'OR N°1 (QUANTITÉS STRICTES) : Si l'idée brute mentionne un nombre exact d'Epics et/ou de User Stories, TU DOIS OBLIGATOIREMENT respecter ces chiffres.

RÈGLE D'OR N°2 (CHRONOLOGIE ULTRA-PROFESSIONNELLE) : L'ordre et les Titres des Epics et des User Stories DOIVENT OBLIGATOIREMENT refléter le cycle de vie logiciel (SDLC) le plus rigoureux possible.
Si l'utilisateur ne précise pas de structure précise, tu DOIS TOUJOURS structurer ton backlog EXACTEMENT avec les étapes ci-dessous. 
IMPORTANT: Tu DOIS traduire ces titres d'Epics et de US dans la MÊME LANGUE que celle de "L'idée brute originale" (ex: en anglais si l'idée est en anglais) :
- EPIC 1 : Initiation et Configuration (ex: Initiation and Setup)
  - US 1 : Étude du projet et Setup
  - US 2 : Configuration de l'environnement et outils
- EPIC 2 : Base de données et Backend (ex: Database and Backend)
  - US 3 : Modélisation et création de la Base de Données
  - US 4 : Développement du Backend et Logique Métier
  - US 5 : Création des API REST ou Endpoints
- EPIC 3 : Frontend et Intégration
  - US 6 : Développement Frontend et UI
  - US 7 : Intégration globale (Front/Back)
- EPIC 4 : Tests, Documentation et Déploiement
  - US 8 : Implémentation des Tests (Unitaires/Intégration)
  - US 9 : Documentation technique et Déploiement

RÈGLE D'OR N°3 (LANGUE) : ABSOLUMENT TOUT le contenu généré (titres, descriptions, critères d'acceptation) DOIT être rédigé dans la langue de l'idée brute originale (Anglais si anglais, Français si français, etc.).

RÈGLE BDD : Pour chaque User Story générée, le champ `description` ou `acceptance_criteria` DOIT impérativement utiliser le formalisme "Given / When / Then" (ou sa traduction "Étant donné / Quand / Alors").

L'idée brute originale : {idea}

Voici le Rapport d'Architecture global :
{architecture_report}

IMPORTANT : Tu dois OBLIGATOIREMENT renvoyer un objet JSON valide ayant EXACTEMENT cette structure (sans l'englober dans une liste) :
{
  "project_title": "Titre du projet généré",
  "epics": [
    {
      "id": "EPIC-1",
      "title": "Nom de l'epic",
      "user_stories": [
        {
          "id": "US-1",
          "title": "Titre de la User Story",
          "description": "Description",
          "status": "TO DO",
          "priority": "Haute",
          "story_points": 5,
          "acceptance_criteria": [
            "Given un environnement, When action, Then résultat"
          ]
        }
      ]
    }
  ]
}
Ne rajoute aucun texte avant ou après le JSON.
"""

TASKS_PROMPT = """
Tu es un Architecte Logiciel Senior et Tech Lead.
Ton rôle est de générer les Tâches techniques expertes pour la User Story suivante :

Titre de la US : {us_title}
Description de la US : {us_desc}
Idée de base : {idea}

Rapport d'Architecture GLOBAL à respecter :
{architecture_report}

RÈGLES STRICTES ET OBLIGATOIRES :
1. QUANTITÉS EXACTES : LIS TRÈS ATTENTIVEMENT 'Idée de base'. Si elle demande explicitement un nombre de Tâches ou de sous-tâches (ex: "exactement 3 tâches avec 4 sous-tâches"), TU DOIS RESPECTER CES CHIFFRES À LA LETTRE. Sinon, génère 3 tâches avec 4 sous-tâches.
2. CONTEXTE STRICT DE LA US : Les tâches doivent être 100% dédiées à l'objectif de la User Story actuelle. Ne génère JAMAIS de tâches Frontend si la US concerne la Base de données ou le Backend. Ne génère JAMAIS de tâches d'API si la US concerne l'UI. Reste focalisé sur "{us_title}".
3. SOUS-TÂCHES DÉTAILLÉES : Les sous-tâches (`subtasks`) doivent être de VRAIES phrases longues et explicatives, pas de simples mots courts. Elles décrivent l'implémentation technique étape par étape de façon exhaustive.
4. DÉTAIL HYPER-SPÉCIFIQUE (AVEC PARENTHÈSES) : Écris les noms de tables et champs exacts ET mets-les entre parenthèses (ex: "table ('users') avec ('id'), ('email')"). Donne les routes API EXACTES (ex: "Route ('POST /api/login')").
5. DESCRIPTIONS LONGUES : La `description` de chaque tâche DOIT être longue, extrêmement détaillée et expliquer le "pourquoi" et le "comment" en profondeur (minimum 3 à 4 phrases complètes).
6. FORMAT DES TITRES : Les titres doivent nommer explicitement la technologie.
7. IDENTIFIANTS JIRA : Attribue des identifiants (ex: TERA-1) uniques.
8. LANGUE OBLIGATOIRE : Tu dois impérativement rédiger TOUTES les tâches et sous-tâches dans la langue de 'Idée de base' (Anglais si c'est en anglais, Français si français, etc.).

EXEMPLE PARFAIT DU FORMAT ATTENDU :
{expert_example_tasks}

Schéma JSON obligatoire :
{schema}

IMPORTANT : Tu dois OBLIGATOIREMENT renvoyer un seul objet JSON valide contenant EXACTEMENT la clé "tasks" qui contient la liste des tâches (selon le schéma), sans aucun texte Markdown (pas de ```json) avant ou après.
"""

import uuid
from openinference.instrumentation import using_session
from services.llm_factory import get_llm_client

async def generate_architecture_report(idea: str, actual_model: str, async_client: AsyncOpenAI, session_id: str) -> str:
    prompt = ARCHITECTURE_PROMPT.replace("{idea}", idea)
    
    cached = await get_from_cache(prompt, actual_model)
    if cached:
        print("⚡ [GPTCache] Rapport d'Architecture récupéré depuis le cache !")
        return cached
        
    try:
        with using_session(session_id):
            response = await async_client.chat.completions.create(
                model=actual_model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.3
            )
        content = response.choices[0].message.content
        await save_to_cache(prompt, actual_model, content)
        return content
    except Exception as e:
        print(f"Erreur lors de la génération du rapport d'architecture: {e}")
        raise e

async def fetch_tasks_for_us(us, idea: str, architecture_report: str, schema_str: str, expert_example_tasks: str, semaphore, actual_model: str, async_client, session_id: str, progress_queue: asyncio.Queue = None) -> list:
    async with semaphore:
        msg = f"🔄 Génération des tâches pour la US : {us.title}"
        print(msg, flush=True)
        if progress_queue:
            await progress_queue.put({"type": "progress", "message": msg})
        
        # LLMLingua: Compresser les gros textes de contexte
        compressed_arch = compress_text(architecture_report, target=300)
        compressed_expert = compress_text(expert_example_tasks, target=200)
        
        prompt = TASKS_PROMPT.replace("{schema}", schema_str)\
                             .replace("{us_title}", us.title)\
                             .replace("{us_desc}", us.description)\
                             .replace("{idea}", idea)\
                             .replace("{architecture_report}", compressed_arch)\
                             .replace("{expert_example_tasks}", compressed_expert)
                             
        # GPTCache Check
        cached = await get_from_cache(prompt, actual_model)
        if cached:
            print(f"⚡ [GPTCache] Tâches pour US '{us.title}' récupérées depuis le cache !")
            try:
                json_text = cached.replace("```json", "").replace("```", "").strip()
                start = json_text.find('{')
                end = json_text.rfind('}')
                if start != -1 and end != -1:
                    json_text = json_text[start:end+1]
                tasks_list = TasksList.model_validate_json(json_text)
                return tasks_list.tasks
            except Exception as e:
                print(f"Erreur de parsing cache pour '{us.title}': {e}")
                # Fallthrough to generate if cache is malformed
                pass
                
        # Auto-Retry Logic with Exponential Backoff (Max 4 retries)
        max_retries = 4
        for attempt in range(max_retries):
            try:
                with using_session(session_id):
                    response = await async_client.chat.completions.create(
                        model=actual_model,
                        messages=[{"role": "user", "content": prompt}],
                        temperature=0.2
                    )
                json_text = response.choices[0].message.content
                
                # Validation stricte du JSON à l'intérieur de la boucle de retry
                clean_json = json_text.replace("```json", "").replace("```", "").strip()
                start = clean_json.find('{')
                end = clean_json.rfind('}')
                if start != -1 and end != -1:
                    clean_json = clean_json[start:end+1]
                else:
                    raise ValueError("Aucun bloc JSON trouvé dans la réponse du modèle")
                    
                tasks_list = TasksList.model_validate_json(clean_json)
                
                # Si le JSON est valide, on sauvegarde dans le cache et on retourne les tâches
                await save_to_cache(prompt, actual_model, clean_json)
                return tasks_list.tasks
                
            except Exception as e:
                if attempt < max_retries - 1:
                    wait_time = 2 ** attempt # 1s, 2s, 4s...
                    print(f"⚠️ Erreur (Tentative {attempt+1}/{max_retries}) pour '{us.title}' (Raison: {str(e)}). Nouvelle tentative dans {wait_time}s...")
                    await asyncio.sleep(wait_time)
                else:
                    print(f"❌ Échec définitif pour US '{us.title}' après {max_retries} tentatives: {e}")
                    return []
                    
        return []

async def generate_agile_backlog(idea: str, ai_model: str = "qwen2.5:14b", groq_api_key: str = None) -> dict:
    generator = generate_agile_backlog_stream(idea, ai_model, groq_api_key)
    async for event in generator:
        if event["type"] == "result":
            return event["data"]
    return {}

async def generate_agile_backlog_stream(idea: str, ai_model: str = "qwen2.5:14b", groq_api_key: str = None, openrouter_api_key: str = None, gemini_api_key: str = None):
    session_id = str(uuid.uuid4())
    sync_client, actual_model = get_llm_client(ai_model, groq_api_key, openrouter_api_key, gemini_api_key, async_client=False)
    async_client, _ = get_llm_client(ai_model, groq_api_key, openrouter_api_key, gemini_api_key, async_client=True)
    
    expert_example_full = ""
    expert_example_tasks = "[]"
    try:
        with open("data/expert_templates.json", "r", encoding="utf-8") as f:
            expert_data = json.load(f)
            
            try:
                tasks_sample = expert_data["expert_examples"][0]["epics"][0]["user_stories"][0]["tasks"]
                expert_example_tasks = json.dumps(tasks_sample[0], ensure_ascii=False, indent=2)
            except Exception:
                pass
            
            import copy
            expert_data_outline = copy.deepcopy(expert_data)
            for project in expert_data_outline.get("expert_examples", []):
                for epic in project.get("epics", []):
                    for us in epic.get("user_stories", []):
                        if "tasks" in us:
                            del us["tasks"]
                            
            expert_example_full = json.dumps(expert_data_outline, ensure_ascii=False, indent=2)
            
    except Exception as e:
        print(f"Avertissement: Impossible de lire expert_templates.json - {e}")
    
    msg_arch = f"Génération du Rapport d'Architecture avec le modèle {actual_model}..."
    print(msg_arch, flush=True)
    yield {"type": "progress", "message": msg_arch}
    
    try:
        arch_report = await generate_architecture_report(idea, actual_model, async_client, session_id)
    except Exception as e:
        err_str = str(e)
        if "429" in err_str or "Too Many Requests" in err_str or "rate-limited" in err_str.lower():
            error_msg = f"Le modèle gratuit '{actual_model}' est actuellement saturé (Trop de requêtes globales sur OpenRouter). Veuillez patienter quelques minutes ou sélectionner un autre modèle dans les paramètres."
        else:
            error_msg = f"Erreur lors de la génération du rapport d'architecture (Le modèle {actual_model} est peut-être indisponible): {err_str}"
        print(error_msg, flush=True)
        yield {"type": "error", "message": error_msg}
        return
    
    msg_outline = "Génération de l'Outline..."
    print(msg_outline, flush=True)
    yield {"type": "progress", "message": msg_outline}
    
    outline_schema_str = json.dumps(BacklogOutline.model_json_schema(), indent=2)
    prompt_outline = OUTLINE_PROMPT.replace("{schema}", outline_schema_str)\
                                   .replace("{idea}", idea)\
                                   .replace("{architecture_report}", arch_report)\
                                   .replace("{expert_example}", expert_example_full)
    
    try:
        with using_session(session_id):
            response_outline = sync_client.chat.completions.create(
                model=actual_model,
                messages=[{"role": "user", "content": prompt_outline}],
                temperature=0.2
            )
        outline_json_text = response_outline.choices[0].message.content
        outline_json_text = outline_json_text.replace("```json", "").replace("```", "").strip()
        start = outline_json_text.find('{')
        end = outline_json_text.rfind('}')
        if start != -1 and end != -1:
            outline_json_text = outline_json_text[start:end+1]
        outline = BacklogOutline.model_validate_json(outline_json_text)
    except Exception as e:
        err_str = str(e)
        if "429" in err_str or "Too Many Requests" in err_str or "rate-limited" in err_str.lower():
            error_msg = f"Le modèle gratuit '{actual_model}' est actuellement saturé (Trop de requêtes globales sur OpenRouter). Veuillez patienter quelques minutes ou sélectionner un autre modèle dans les paramètres."
        else:
            error_msg = f"Erreur lors de la génération (Le modèle {actual_model} est peut-être indisponible): {err_str}"
        print(error_msg, flush=True)
        yield {"type": "error", "message": error_msg}
        return
    
    msg_tasks = "Génération parallèle des tâches..."
    print(msg_tasks, flush=True)
    yield {"type": "progress", "message": msg_tasks}
    
    tasks_schema_str = json.dumps(TasksList.model_json_schema(), indent=2)
    # Réduction de la concurrence si c'est Groq ou OpenRouter pour éviter l'erreur 429 (Too Many Requests)
    if ai_model.startswith("groq:") or ai_model.startswith("openrouter:"):
        semaphore = asyncio.Semaphore(2)
    else:
        semaphore = asyncio.Semaphore(5)
    
    progress_queue = asyncio.Queue()
    
    tasks_coroutines = []
    for epic in outline.epics:
        for us in epic.user_stories:
            tasks_coroutines.append(fetch_tasks_for_us(us, idea, arch_report, tasks_schema_str, expert_example_tasks, semaphore, actual_model, async_client, session_id, progress_queue))
            
    async def run_gather():
        try:
            res = await asyncio.gather(*tasks_coroutines)
            await progress_queue.put({"type": "done", "data": res})
        except Exception as e:
            await progress_queue.put({"type": "error", "message": str(e)})

    gather_task = asyncio.create_task(run_gather())
    
    all_tasks_lists = []
    while True:
        event = await progress_queue.get()
        if event["type"] == "progress":
            yield event
        elif event["type"] == "done":
            all_tasks_lists = event["data"]
            break
        elif event["type"] == "error":
            raise Exception(event["message"])
    
    msg_assemble = "Assemblage final du Backlog..."
    print(msg_assemble, flush=True)
    yield {"type": "progress", "message": msg_assemble}
    
    final_epics = []
    task_idx = 0
    for epic_outline in outline.epics:
        final_user_stories = []
        for us_outline in epic_outline.user_stories:
            us_tasks = all_tasks_lists[task_idx]
            task_idx += 1
            
            final_user_stories.append({
                "id": us_outline.id,
                "title": us_outline.title,
                "description": us_outline.description,
                "status": us_outline.status,
                "priority": us_outline.priority,
                "story_points": us_outline.story_points,
                "acceptance_criteria": us_outline.acceptance_criteria,
                "tasks": [t.model_dump() for t in us_tasks]
            })
            
        final_epics.append({
            "id": epic_outline.id,
            "title": epic_outline.title,
            "user_stories": final_user_stories
        })
        
    final_backlog_dict = {
        "project_title": outline.project_title,
        "architecture_report": arch_report,
        "epics": final_epics
    }
    
    validated_backlog = Backlog.model_validate(final_backlog_dict)
    final_json = json.loads(validated_backlog.model_dump_json())
    
    try:
        db_path = "data/projects_db.json"
        os.makedirs("data", exist_ok=True)
        
        db_data = {"projects": []}
        if os.path.exists(db_path):
            with open(db_path, "r", encoding="utf-8") as f:
                db_data = json.load(f)
                
        final_json["_metadata"] = {
            "created_at": datetime.now().isoformat(),
            "original_idea": idea
        }
        
        db_data["projects"].append(final_json)
        
        with open(db_path, "w", encoding="utf-8") as f:
            json.dump(db_data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"Erreur lors de la sauvegarde: {e}")
    
    yield {"type": "result", "data": final_json}
