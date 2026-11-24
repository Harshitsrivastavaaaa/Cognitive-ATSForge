"""Skill vocabulary: canonical names, categories, and detection of tech terms in text."""
from __future__ import annotations

import re

CATEGORIES = {
    "Languages": ["Python", "Java", "JavaScript", "TypeScript", "C", "C++", "C#", "Go", "Rust", "Ruby", "PHP",
                  "Swift", "Kotlin", "Scala", "R", "MATLAB", "SQL", "Bash", "PowerShell", "Perl", "Dart",
                  "Objective-C", "HTML", "CSS", "Solidity", "VBA"],
    "Frameworks & Libraries": ["React", "Angular", "Vue", "Next.js", "Node.js", "Express", "Django", "Flask",
                               "FastAPI", "Spring", "Spring Boot", ".NET", "ASP.NET", "Ruby on Rails", "Laravel",
                               "jQuery", "Bootstrap", "Tailwind CSS", "TensorFlow", "PyTorch", "Keras",
                               "scikit-learn", "Pandas", "NumPy", "Redux", "GraphQL", "React Native", "Flutter",
                               "Selenium", "Jest", "pytest", "JUnit", "LangChain", "Hugging Face", "OpenCV"],
    "Cloud & DevOps": ["AWS", "Azure", "Google Cloud", "Docker", "Kubernetes", "Terraform", "Ansible", "Jenkins",
                       "CI/CD", "GitHub Actions", "GitLab CI", "Linux", "Nginx", "Heroku", "Serverless",
                       "AWS Lambda", "EC2", "S3", "CloudFormation", "Prometheus", "Grafana", "Vercel"],
    "Databases": ["PostgreSQL", "MySQL", "SQLite", "MongoDB", "Redis", "Oracle", "SQL Server", "DynamoDB",
                  "Cassandra", "Elasticsearch", "Firebase", "Snowflake", "BigQuery", "Supabase"],
    "Tools": ["Git", "GitHub", "GitLab", "Bitbucket", "Jira", "Confluence", "Figma", "Postman", "VS Code",
              "Tableau", "Power BI", "Excel", "Jupyter", "Kafka", "RabbitMQ", "Airflow", "Spark", "Hadoop",
              "Salesforce", "SAP", "Photoshop", "Illustrator", "Notion", "Slack", "Trello"],
    "Practices": ["Agile", "Scrum", "Kanban", "REST APIs", "Microservices", "TDD", "Unit Testing",
                  "Machine Learning", "Deep Learning", "NLP", "Computer Vision", "Data Analysis", "OOP",
                  "System Design", "DevOps", "MLOps", "ETL", "Data Structures", "Algorithms"],
}

ALIASES = {
    "postgres": "PostgreSQL", "postgresql": "PostgreSQL", "js": "JavaScript", "ts": "TypeScript",
    "node": "Node.js", "nodejs": "Node.js", "node js": "Node.js", "reactjs": "React", "react.js": "React",
    "vue.js": "Vue", "vuejs": "Vue", "nextjs": "Next.js", "k8s": "Kubernetes", "golang": "Go",
    "gcp": "Google Cloud", "google cloud platform": "Google Cloud", "amazon web services": "AWS",
    "ml": "Machine Learning", "dl": "Deep Learning", "rest": "REST APIs", "rest api": "REST APIs",
    "restful apis": "REST APIs", "restful api": "REST APIs", "sklearn": "scikit-learn", "tailwind": "Tailwind CSS",
    "ci cd": "CI/CD", "cicd": "CI/CD", "ms excel": "Excel", "microsoft excel": "Excel", "powerbi": "Power BI",
    "rails": "Ruby on Rails", "mssql": "SQL Server", "html5": "HTML", "css3": "CSS", "unit tests": "Unit Testing",
    "lambda": "AWS Lambda", "vscode": "VS Code", "mongo": "MongoDB", "dotnet": ".NET",
}

CANON: dict[str, str] = {}
CATEGORY_OF: dict[str, str] = {}
for cat, items in CATEGORIES.items():
    for it in items:
        CANON[it.lower()] = it
        CATEGORY_OF[it] = cat
for a, c in ALIASES.items():
    CANON[a] = c

# Too ambiguous to detect inside free text ("go to", "the rest", "C grade"...)
_NO_DETECT = {"c", "r", "go", "rest", "spark", "express", "swift", "excel", "lambda", "s3", "ts", "js", "ml", "dl",
              "spring", "slack", "notion", "node", "sap", "oracle", "agile", "scrum"}


def canonical(item: str) -> str:
    s = item.strip().strip(".")
    return CANON.get(s.lower(), s)


def _pattern(term: str) -> re.Pattern:
    return re.compile(r"(?<![A-Za-z0-9+#.])" + re.escape(term) + r"(?![A-Za-z0-9+#])", re.I)


_DETECT = [(_pattern(k), v) for k, v in CANON.items() if k not in _NO_DETECT and len(k) > 1]


def terms_in(text: str, extra: list[str] | tuple = ()) -> set[str]:
    """Canonical tech terms (plus any `extra` keywords) mentioned in text."""
    found = {canon.lower() for pat, canon in _DETECT if pat.search(text)}
    for kw in extra:
        if len(kw) > 2 and _pattern(kw).search(text):
            found.add(canonical(kw).lower())
    return found


def new_terms(output: str, source: str, extra: list[str] | tuple = ()) -> set[str]:
    return terms_in(output, extra) - terms_in(source, extra)
