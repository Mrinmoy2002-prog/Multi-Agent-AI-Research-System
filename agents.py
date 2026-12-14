# from dotenv import load_dotenv
# import os
# import requests
# from tiktoken import model

# load_dotenv()

# from langchain_groq import ChatGroq
# from langchain_mistralai import ChatMistralAI
# from langchain.tools import tool
# from langchain_core.messages import HumanMessage, ToolMessage
# from tavily import TavilyClient
# from rich import print
# from langchain.agents import create_agent 
# from langchain.agents.middleware import wrap_tool_call
# from langchain_core.prompts import ChatPromptTemplate
# from langchain_core.output_parsers import StrOutputParser
# from tools import get_web_content, scrape_website_url

# #model setup
# # llm = ChatMistralAI(model="mistral-small-latest", temperature=0)
# llm = ChatGroq(model="openai/gpt-oss-20b", temperature=0)



# # web_search_tool 
# def build_search_agent():
#     return create_agent(
#         model=llm,
#         tools = [get_web_content])


# #web scrapper agent 

# def build_reader_agent():
#     return create_agent(
#         model=llm,
#         tools = [scrape_website_url]
#     )


# writer_prompt = ChatPromptTemplate.from_messages([
#     ("system", "You are an expert research writer. Write clear, structured and insightful reports."),
#     ("human", """Write a detailed research report on the topic below.

# Topic: {topic}

# Research Gathered:
# {research}

# Structure the report as:
# - Introduction
# - Key Findings (minimum 3 well-explained points)
# - Conclusion
# - Sources (list all URLs found in the research)

# Be detailed, factual and professional."""),
# ])

# writer_chain = writer_prompt | llm | StrOutputParser()

# #critic_chain 

# critic_prompt = ChatPromptTemplate.from_messages([
#      ("system", "You are a sharp and constructive research critic. Be honest and specific."),
#     ("human", """Review the research report below and evaluate it strictly.

# Report:
# {report}

# Respond in this exact format:

# Score: X/10

# Strengths:
# - ...
# - ...

# Areas to Improve:
# - ...
# - ...

# One line verdict:
# ..."""),
# ])

# critic_chain = critic_prompt | llm | StrOutputParser()


# if __name__ == "__main__":
#     topic = "The impact of AI on the job market in 2024"
#     memory_state = {}

#     # Step 1: Search for information
#     print("\n"+"="*50)
#     print("step 1 - search agent is working ...")
#     print("="*50)
#     search_agent = build_search_agent()
#     search_results = search_agent.invoke({
#             "messages": [
#                 ("user", f"Search for most recent and reliable information on the topic: {topic}")
#             ]
#     })
#     print("\n search result ",search_results["messages"][-1].content)




import os
import time
from dotenv import load_dotenv
from rich import print

from langchain_groq import ChatGroq
from langchain_mistralai import ChatMistralAI
from langchain.agents import create_agent
from langchain.agents.middleware import wrap_tool_call
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser

from tools import get_web_content, scrape_website_url

# Load environment variables (like GROQ_API_KEY and MISTRAL_API_KEY) from .env
load_dotenv()

# Keep tool responses around ~1,500 tokens so huge web dumps don't blow past the 8k TPM cap
MAX_TOOL_CHARS = 6000

# Pause briefly between stages so tokens from one step can clear the 60-second window
STEP_COOLDOWN_SECONDS = 4


# --- Model Setup ---

# Lighter model setup for search and scraping loops where tool outputs add up fast
agent_llm = ChatGroq(
    model="openai/gpt-oss-20b",
    temperature=0,
    max_tokens=1024,
    max_retries=5,
    reasoning_effort="low",
)

# Slightly higher output budget for drafting and critiquing the final report
writer_llm = ChatGroq(
    model="openai/gpt-oss-20b",
    temperature=0,
    max_tokens=2048,
    max_retries=5,
    reasoning_effort="low",
)

# Optional: Swap writer_llm to Mistral if you want to keep Groq strictly for search/scraping
# writer_llm = ChatMistralAI(model="mistral-small-latest", temperature=0, max_tokens=2048)


# --- Middleware ---

@wrap_tool_call
def truncate_tool_output(request, handler):
    """Trim overly long tool outputs before sending them back to the model."""
    result = handler(request)

    # Only slice plain string content so we don't break non-string tool responses
    if hasattr(result, "content") and isinstance(result.content, str):
        if len(result.content) > MAX_TOOL_CHARS:
            result.content = (
                result.content[:MAX_TOOL_CHARS]
                + "\n...[trimmed to stay within token limits]"
            )

    return result


# --- Agents ---

def build_search_agent():
    """Create the web search agent with output truncation enabled."""
    return create_agent(
        model=agent_llm,
        tools=[get_web_content],
        middleware=[truncate_tool_output],
    )


def build_reader_agent():
    """Create the webpage reader/scraper agent with output truncation enabled."""
    return create_agent(
        model=agent_llm,
        tools=[scrape_website_url],
        middleware=[truncate_tool_output],
    )


# --- Chains ---

writer_prompt = ChatPromptTemplate.from_messages([
    (
        "system",
        "You are an expert research writer. Write clear, structured, and insightful reports.",
    ),
    (
        "human",
        """Write a detailed research report on the topic below.

Topic: {topic}

Research Gathered:
{research}

Structure the report as:
- Introduction
- Key Findings (minimum 3 well-explained points)
- Conclusion
- Sources (list all URLs found in the research)

Be detailed, factual, and professional.""",
    ),
])

writer_chain = writer_prompt | writer_llm | StrOutputParser()


critic_prompt = ChatPromptTemplate.from_messages([
    (
        "system",
        "You are a sharp and constructive research critic. Be honest and specific.",
    ),
    (
        "human",
        """Review the research report below and evaluate it strictly.

Report:
{report}

Respond in this exact format:

Score: X/10

Strengths:
- ...
- ...

Areas to Improve:
- ...
- ...

One line verdict:
...""",
    ),
])

critic_chain = critic_prompt | writer_llm | StrOutputParser()


if __name__ == "__main__":
    topic = "The impact of AI on the job market in 2024"
    memory_state = {}

    # Step 1: Gather initial search results
    print("\n" + "=" * 50)
    print("Step 1 - Search agent is working...")
    print("=" * 50)

    search_agent = build_search_agent()
    search_results = search_agent.invoke({
        "messages": [
            ("user", f"Search for the most recent and reliable information on the topic: {topic}")
        ]
    })

    research_summary = search_results["messages"][-1].content
    memory_state["research"] = research_summary
    print("\nSearch result:\n", research_summary)

    # Give the rate-limit window a short breather before the next stage runs
    time.sleep(STEP_COOLDOWN_SECONDS)