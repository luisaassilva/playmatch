// Endereço da API. Troque pela URL do seu serviço no Render depois do deploy.
window.PLAYMATCH_API_URL =
  ["localhost", "127.0.0.1"].includes(location.hostname)
    ? "http://localhost:8000"
    : "https://playmatch-api.onrender.com";
