// Endereço da API. Troque pela URL do seu serviço no Render depois do deploy.
window.PLAYMATCH_API_URL =
  ["localhost", "127.0.0.1"].includes(location.hostname)
    ? "http://localhost:8000"
    : "https://playmatch-api.onrender.com";

// Se a API não responder em 8 s, a página usa os artefatos de web/data (modo demonstração).
// Depois que a API estiver publicada no Render, troque para false.
window.PLAYMATCH_LOCAL_FALLBACK = true;
