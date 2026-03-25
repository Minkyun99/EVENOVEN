self.memory_max_chars = int(os.getenv("MEMORY_MAX_CHARS", "300"))
self.memory_use_llm = os.getenv("MEMORY_USE_LLM", "true").strip().lower() in {"1", "true", "y", "yes", "on"}