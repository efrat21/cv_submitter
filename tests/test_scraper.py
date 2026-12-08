import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from src.job_agent.devbg.scraper import fetch_jobs, parse_job, Job

example_job = Job(
    url="https://devbg.com/jobs",
    title="Software Engineer",
    company="Google",
    description="Software Engineer at Google",
    requirements=["Software Engineer at Google"],
    benefits=["Software Engineer at Google"],
    location="Sofia",
    employment_type="Full-time"
)

example_job_text = """DEV.BG
Обяви
IT обяви София
IT обяви Варна
IT обяви Русе
IT обяви Бургас
IT обяви Пловдив
Fully Remote IT обяви
Компании
Събития
Месечните събития на DEV.BG
Потребителски групи
DEV.BG All in One 2026
Digest
Статии
Подкаст
AI Workshops
За DEV.BG
За нас
Екипът на DEV.BG
Премиум IT обяви
За работодатели
Контакти
Партньори
EN
Вход
Създай профил
Scaling Innovation with AI: From Code to Systems – регистрирай се за събитието на Experian, за да разбереш как!


Nortal
AI & Tooling Engineer
ApplyКандидатствай
 София  Hybrid
Комбиниран модел на работа, позволяващ на служителите съчетание между работа в офиса и работа от разстояние.
Обявата е публикувана в следните категории
Data Science 197 ML/AI/Data modelling 105
Виж обявата на картата
+
Публикувана преди 2 седмици

Запази
Съобщи проблемMegaphone icon
Tech Stack / Изисквания








We’re Nortal. We think big and create cutting-edge digital solutions with a global reach. And with 25 years of experience, 2,700+ professional experts, and half a billion people worldwide impacted by our work, we believe we’ve got the numbers to back up that statement.

Our global teams have played a significant role in many Fortune 500 companies’ projects and systems and have been the driving force of digital transformation for governments, healthcare institutions, and leading enterprises worldwide. We combine best-in-class strategic consulting with software engineering, data, and design practices to bring our visions to life.

The client you’ll work with:  

News UK is one of the leading media businesses in the UK and Ireland. Our news brands include The Times, The Sunday Times, The Sun, The Sun on Sunday and The TLS. Our national broadcast brands include talkSPORT, Times Radio, Talk and Virgin Radio UK, and we have market-leading local stations across Ireland. Our world-famous brands provide news, analysis, opinion and entertainment to almost 40 million people each month. Spanning print and pixel, audio and video, events and experiences, our multi-format brands are home to a plurality of opinion, representing the diverse communities we serve. News UK is wholly owned by News Corp.

The role:

You will join the Business Operations team of our client, News UK, as a AI & Tooling Engineer.

This is a dual-function role within News UK’s Technology department that sits at the intersection of internal operations and cutting-edge AI. We are seeking a collaborative AI & Tooling Engineer who will act as both an administrator and enabler, fully owning, optimising, and managing the tools across the department and helping the team to leverage AI within their ways of working. In this role, you will partner with cross-functional teams (Product, BA, Design, Delivery, and Engineering) to oversee the software and tooling estate, as well as design and develop intelligent AI agents that automate and optimise the daily workflows.

While most of the tools are set up to be self-service, you will provide tooling administrative support and guidance for the Tech team when needed. Tooling administration for all core tools includes defining, auditing and managing user permissions, setting up workspace structures and user access for News UK’s teams.

As part of this role you will also be responsible for ensuring that the tooling stack is optimally run and integrated into modern AI enabled ways of working, to help teams increase their operational efficiency. Your mission is to bridge the gap between „working hard“ and „working smart“ by leveraging the latest in AI and AI agents to remove friction, kill „busy work,“ and enable our teams to focus on creating value.

Responsibilities

Maintain Tools: Audit and manage software like Atlassian, Slack and Miro to keep them secure, cost-effective, and easy to use.
Simplify Processes: Regularly audit our tooling landscape, remove unnecessary steps, fields, and notifications so our tools stay simple and helpful. Monitor our usage, watch for redundant tools, support the renewal of tooling contracts within News. Build AI Tools: Work with different teams to support the creation of custom AI agents and automate their workflows.
Optimise the Atlassian suite: Design clear, effective work management such as workflows in Atlassian Jira (Software and Service Management) that make it easy for teams to track their work from Product to Delivery to Engineering.
Create Automations: Use automation tools and scripts to handle administrative tasks and connect our internal tools via APIs, web hooks into e.g. Slack, custom status flows, and cross platform triggers.
Manage AI Features: Set up and manage AI features within our tools, like Atlassian Rovo, to help teams use these to access data and reports quickly.
Teach Others: Create guides to help teams learn how to use new tools and automated processes. Working with team atlassian champions, empowering them to support their teams.
Qualifications

About You

Atlassian Expert: You have strong experience managing the Atlassian enterprise tools such as Jira and Confluence, including implementing complex configurations and permissions.
Strong Communicator: You can explain technical concepts in simple terms and listen to teams to help solve their problems.
Systems Thinker: You can look at a manual process and figure out how to turn it into a clean, automated or AI enabled system.
Tech-Savvy: You are excited about AI and understand how to use prompts and machine learning to improve how we work.
Continuous Learner: You stay up to date with new technology and enjoy testing new AI tools to see if they can help our company.
Required Skills & Experience:

Proven experience of running administrative backends of enterprise collaboration software such as Atlassian suite and Miro, maintaining permissions and managing of licenses, renewal of our enterprise software and monitoring the overall health of the tooling ecosystem.
Experience building automated workflows and deploying AI features within business tools, via webhooks and APIs.
Experience in implementation workflows to improve processes.
AI Expertise: Hands-on experience with AI prompt engineering
Coding Knowledge: Familiarity with Python, TypeScript, or low-code automation platforms like n8n.
Experience working with APIs (REST/GraphQL), webhooks, and Jira Query Language (JQL).
Background: 3+ years in workflow automation and Jira Cloud administration.
Excellent communicator, ability to collaborate seamlessly with multiple disciplines to understand their needs.
Desired:

Strategic Planning: Experience looking ahead to consolidate tools and manage change when rolling out new systems.
Methodology: Understanding of Agile (Scrum/Kanban) and Lean principles.
Data: Experience setting up reporting metrics and tracking progress.
Atlassian Certification (ACP-100 or ACP-120).
Experience in Agile methodology such as Scrum & Kanban
Knowledge of Jira Assets & marketplace apps for tracking usage.
Why work with us:

Great work-life balance
Competitive remuneration package
Exceptional social package & special discounts
Supplemental health & dental care
Psychological counselling & mental health activities
Learning & Development opportunities
Team bonding events
Sport initiatives
Excellent office location & facilities
How to apply:

If you recognize yourself in this role, please send your CV in English using the button below.

Our team would be excited to get in touch if your skillset and experience match the profile we look for. Of course, all applications will be treated as strictly confidential.

Кандидатствай
+
Кандидатура за позиция
AI & Tooling Engineer
Вашите данни*
Име и Фамилия*
Email*
Съобщение / мотивационно писмо до компанията
Започни да пишеш тук...

Файлове, свързани с кандидатурата Ви (макс. 10MB)*
Пуснете
или
качете файл
0 от 5
Потвърдете, че не сте робот*
98-51= 

* Съгласен съм DEV.BG да обработва личните ми данни съгласно Уведомлението за поверителност

За компанията
Виж повече информация и мнения за Nortal

Повече за компанията
Всички обяви на компанията
6
DEV.BG Logo
Job board за IT обяви
За DEV.BG
Контакти
За работодатели
Общи Условия
Споразумение за обработване на лични данни
Уведомление за поверителност
Политика за използване на бисквитки
DEV.BG Events
Потребителски групи
ИТ Събития
Партньори
Подкаст
DEV.BG Jobs
ИТ Обяви за работа
Referenced on Jobboardfinder
Последвайте ни
Facebook icon
LinkedIn icon
TikTok icon
Instagram icon
Youtube icon"""

def test_job_model():
    assert example_job is not None
    assert example_job.url == "https://devbg.com/jobs"
    assert example_job.title == "Software Engineer"
    assert example_job.company == "Google"
    assert example_job.description == "Software Engineer at Google"
    assert example_job.requirements == ["Software Engineer at Google"]
    assert example_job.benefits == ["Software Engineer at Google"]
    assert example_job.location == "Sofia"
    assert example_job.employment_type == "Full-time"

def test_job_parsing():
    job = parse_job(example_job_text)
    assert job is not None
    assert job.url == "https://devbg.com/jobs"
    assert job.title == "Software Engineer"
    assert job.company == "Google"
    assert job.description == "Software Engineer at Google"
    assert job.requirements == ["Software Engineer at Google"]
    assert job.benefits == ["Software Engineer at Google"]
    assert job.location == "Sofia"
    assert job.employment_type == "Full-time"

def test_fetch_jobs():
    jobs = fetch_jobs("https://dev.bg/company/jobs/ml-ai-data/?_seniority=intern%2Cjunior%2Cmid-level")
    assert jobs is not None
    assert len(jobs) > 0
    assert all(isinstance(job, Job) for job in jobs)

if __name__ == "__main__":
    test_job_model()
    test_fetch_jobs()