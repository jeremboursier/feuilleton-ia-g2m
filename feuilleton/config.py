"""Configuration : tout vient de l'environnement (.env), aucune clé dans le code."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # python-dotenv est optionnel
    pass

ROOT = Path(__file__).resolve().parent.parent
PKG = Path(__file__).resolve().parent


def _f(name: str, default: float) -> float:
    v = os.getenv(name, "").strip()
    return float(v) if v else default


def _i(name: str, default: int) -> int:
    v = os.getenv(name, "").strip()
    return int(v) if v else default


def _s(name: str, default: str = "") -> str:
    return os.getenv(name, "").strip() or default


@dataclass(frozen=True)
class Settings:
    db_path: Path
    outputs: Path
    anthropic_key: str
    gemini_key: str
    mock: bool
    author_model: str
    checker_model: str
    archivist_model: str
    judge_model: str
    image_model: str
    min_score: float
    max_iterations: int
    max_cost_eur: float
    max_tool_turns: int
    max_image_retries: int
    images_per_chapter: int
    usd_eur: float
    provider: str = "auto"  # PROVIDER : auto | local | anthropic | gemini | mock
    ollama_url: str = "http://localhost:11434"
    local_author_model: str = "gemma4:12b"
    local_judge_model: str = "ministral-3:8b"
    local_checker_model: str = "gemma4:12b"
    ollama_num_ctx: int = 16384
    drawthings_url: str = "http://127.0.0.1:7860"
    dt_seed: int = 424242
    dt_steps: int = 20
    dt_cfg: float = 3.5
    dt_width: int = 768
    dt_height: int = 576
    dt_strength: float = 0.9
    dt_img2img: bool = False
    local_text: str = "ollama"  # LOCAL_TEXT=mock : texte simulé, images Draw Things réelles
    dt_sampler: str = "Euler A Trailing"

    @property
    def local(self) -> bool:
        return not self.mock and self.provider == "local"

    @property
    def forced_mock(self) -> bool:
        return self.mock or self.provider == "mock"

    # Fournisseur effectif de chaque rôle : "ollama", "drawthings", "anthropic", "gemini" ou "mock"
    @property
    def author_provider(self) -> str:
        if self.forced_mock:
            return "mock"
        if self.local:
            return "mock" if self.local_text == "mock" else "ollama"
        return "mock" if not self.anthropic_key else "anthropic"

    @property
    def archivist_provider(self) -> str:
        return self.author_provider

    @property
    def judge_provider(self) -> str:
        if self.forced_mock:
            return "mock"
        if self.local:
            return self.author_provider
        if self.gemini_key:
            return "gemini"
        if self.anthropic_key:
            return "anthropic"  # repli : même famille que l'auteur, moins bon (voir docs/TECHNIQUE.md §4.2)
        return "mock"

    @property
    def image_provider(self) -> str:
        if self.forced_mock:
            return "mock"
        if self.local:
            return "drawthings"
        return "mock" if not self.gemini_key else "gemini"

    @property
    def checker_provider(self) -> str:
        if self.forced_mock:
            return "mock"
        if self.local:
            return self.author_provider
        return "mock" if not self.anthropic_key else "anthropic"


def load() -> Settings:
    return Settings(
        db_path=Path(_s("DB_PATH", str(ROOT / "data" / "feuilleton.db"))),
        outputs=Path(_s("OUTPUTS_DIR", str(ROOT / "outputs"))),
        anthropic_key=_s("ANTHROPIC_API_KEY"),
        gemini_key=_s("GEMINI_API_KEY") or _s("GOOGLE_API_KEY"),
        mock=_s("MOCK", "false").lower() in ("1", "true", "yes", "oui"),
        author_model=_s("AUTHOR_MODEL", "claude-sonnet-5-5"),
        checker_model=_s("CHECKER_MODEL", "claude-haiku-5-5"),
        archivist_model=_s("ARCHIVIST_MODEL", "claude-haiku-5-5"),
        judge_model=_s("JUDGE_MODEL", "gemini-3-flash-preview"),
        image_model=_s("IMAGE_MODEL", "gemini-3-pro-image-preview"),
        min_score=_f("MIN_SCORE", 0.80),
        max_iterations=_i("MAX_ITERATIONS", 3),
        max_cost_eur=_f("MAX_COST_EUR", 1.50),
        max_tool_turns=_i("MAX_TOOL_TURNS", 4),
        max_image_retries=_i("MAX_IMAGE_RETRIES", 1),
        images_per_chapter=_i("IMAGES_PER_CHAPTER", 2),
        usd_eur=_f("USD_EUR", 0.92),
        provider=_s("PROVIDER", "auto").lower(),
        ollama_url=_s("OLLAMA_URL", "http://localhost:11434").rstrip("/"),
        local_author_model=_s("LOCAL_AUTHOR_MODEL", "gemma4:12b"),
        local_judge_model=_s("LOCAL_JUDGE_MODEL", "ministral-3:8b"),
        local_checker_model=_s("LOCAL_CHECKER_MODEL", "gemma4:12b"),
        ollama_num_ctx=_i("OLLAMA_NUM_CTX", 16384),
        drawthings_url=_s("DRAWTHINGS_URL", "http://127.0.0.1:7860").rstrip("/"),
        dt_seed=_i("DT_SEED", 424242),
        dt_steps=_i("DT_STEPS", 20),
        dt_cfg=_f("DT_CFG", 3.5),
        dt_width=_i("DT_WIDTH", 768),
        dt_height=_i("DT_HEIGHT", 576),
        dt_strength=_f("DT_STRENGTH", 0.9),
        local_text=_s("LOCAL_TEXT", "ollama").lower(),
        dt_img2img=_s("DT_IMG2IMG", "false").lower() in ("1", "true", "yes", "oui"),
        dt_sampler=_s("DT_SAMPLER", "Euler A Trailing"),
    )


# Prix en USD. Claude : grille Anthropic (novembre 2026). Gemini : À VÉRIFIER le jour J,
# surchargeables par variables d'environnement. Le coût affiché vient de response.usage.
PRICES_PER_MTOK: dict[str, tuple[float, float]] = {
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-opus-5-5": (4.00, 20.00),
}
CACHE_READ_FACTOR = 0.10  # lecture de cache facturée ~10 % du prix d'entrée


def price_for(model: str) -> tuple[float, float]:
    if model in PRICES_PER_MTOK:
        return PRICES_PER_MTOK[model]
    if model.startswith("gemini"):
        return (_f("GEMINI_PRICE_IN", 0.50), _f("GEMINI_PRICE_OUT", 3.00))
    if model == "mock" or ":" in model:  # modèles Ollama (nom:taille) : locaux, gratuits
        return (0.0, 0.0)
    return (_f("DEFAULT_PRICE_IN", 3.0), _f("DEFAULT_PRICE_OUT", 15.0))


def image_price(model: str) -> float:
    return 0.0 if model in ("mock", "drawthings") else _f("IMAGE_PRICE_USD", 0.134)


settings = load()
