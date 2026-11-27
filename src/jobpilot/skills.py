"""A vocabulary of tech skills and their aliases, used to read skills out of a resume
or a job description without any AI model."""

from __future__ import annotations

import re

# canonical name -> aliases (lowercase). The canonical name is also matched.
SKILLS: dict[str, list[str]] = {
    # languages
    "python": [],
    "java": [],
    "go": ["golang"],
    "javascript": ["js", "es6"],
    "typescript": ["ts"],
    "sql": ["mysql", "postgresql", "postgres", "sqlite", "pl/sql", "plsql"],
    "c++": ["cpp"],
    "c": [],
    "c#": ["csharp", ".net", "dotnet"],
    "rust": [],
    "kotlin": [],
    "scala": [],
    "php": ["laravel"],
    "ruby": ["rails", "ruby on rails"],
    "bash": ["shell scripting", "shell"],
    # backend
    "fastapi": [],
    "django": [],
    "flask": [],
    "spring boot": ["spring", "springboot"],
    "node.js": ["nodejs", "node", "express", "express.js", "nestjs"],
    "rest api": ["rest", "restful", "rest apis", "api development", "apis"],
    "graphql": [],
    "grpc": [],
    "microservices": ["microservice"],
    "oauth": ["oauth2", "jwt"],
    # frontend
    "react": ["react.js", "reactjs"],
    "next.js": ["nextjs"],
    "angular": [],
    "vue": ["vue.js", "vuejs"],
    "html": ["html5"],
    "css": ["css3", "tailwind", "tailwindcss"],
    # data / infra
    "redis": [],
    "mongodb": ["mongo"],
    "kafka": [],
    "rabbitmq": [],
    "elasticsearch": ["opensearch"],
    "docker": ["docker compose", "docker-compose"],
    "kubernetes": ["k8s"],
    "aws": ["amazon web services", "ec2", "s3", "lambda"],
    "gcp": ["google cloud"],
    "azure": [],
    "linux": ["unix"],
    "git": ["github", "gitlab"],
    "ci/cd": ["cicd", "ci cd", "github actions", "jenkins"],
    "terraform": [],
    # AI / ML
    "machine learning": ["ml"],
    "deep learning": ["dl"],
    "nlp": ["natural language processing"],
    "llm": ["llms", "large language models", "large language model"],
    "generative ai": ["genai", "gen ai", "generative-ai"],
    "rag": ["retrieval augmented generation", "retrieval-augmented generation"],
    "ai agents": ["agents", "agentic", "agentic ai", "multi-agent", "ai agent"],
    "prompt engineering": ["prompting"],
    "llm evaluation": ["evals", "model evaluation", "llm evals", "llm-as-a-judge"],
    "mcp": ["model context protocol"],
    "function calling": ["tool calling", "tool use"],
    "langchain": [],
    "langgraph": [],
    "llamaindex": ["llama index", "llama-index"],
    "embeddings": ["embedding"],
    "vector database": ["vector db", "chromadb", "pinecone", "faiss", "weaviate", "qdrant", "pgvector"],
    "fine-tuning": ["fine tuning", "finetuning", "lora", "sft", "rlhf"],
    "pytorch": ["torch"],
    "tensorflow": ["keras"],
    "hugging face": ["huggingface", "transformers"],
    "scikit-learn": ["sklearn", "scikit learn"],
    "pandas": [],
    "numpy": [],
    "openai api": ["openai", "gpt-4", "chatgpt"],
    # practices / CS
    "data structures": ["dsa", "data structures and algorithms", "algorithms"],
    "oop": ["object oriented", "object-oriented programming", "oops"],
    "dbms": ["database management"],
    "operating systems": ["os"],
    "computer networks": ["networking"],
    "system design": ["low level design", "high level design", "lld", "hld"],
    "pytest": ["unit testing", "automated testing", "test automation"],
    "selenium": ["playwright"],
}

# Short aliases that are also common English words are only trusted in a skills list
# (e.g. Naukri's "tagsAndSkills"), not in free text.
AMBIGUOUS = {"go", "c", "ts", "js", "ml", "dl", "os", "rest", "node", "shell", "agents",
             "spring", "apis", "evals", "prompting", "networking", "embedding"}

_PATTERNS: list[tuple[str, re.Pattern[str], bool]] = []
for name, aliases in SKILLS.items():
    for term in [name, *aliases]:
        # \b fails next to symbols like "+" or "#", so use look-arounds on word chars.
        pattern = re.compile(r"(?<![\w.+#])" + re.escape(term) + r"(?![\w+#])", re.IGNORECASE)
        _PATTERNS.append((name, pattern, term in AMBIGUOUS))


def extract(text: str, *, trusted_list: bool = False) -> set[str]:
    """Canonical skills mentioned in text. Ambiguous short aliases count only when the
    text is a skills list (trusted_list=True)."""
    found: set[str] = set()
    for name, pattern, ambiguous in _PATTERNS:
        if ambiguous and not trusted_list:
            continue
        if pattern.search(text):
            found.add(name)
    return found
