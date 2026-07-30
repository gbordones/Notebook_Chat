import os
import pypdf
import numpy as np
import pickle
import hashlib
from sentence_transformers import SentenceTransformer

class LocalRAG:
    def __init__(self, docs_dir):
        print(f"DEBUG: Cargando LocalRAG en {docs_dir}", flush=True)
        self.docs_dir = docs_dir
        self.cache_file = os.path.join(docs_dir, 'rag_cache.pkl')
        self.documents = []

        self.chunk_size = int(os.getenv("RAG_CHUNK_SIZE", "1800"))
        self.overlap = int(os.getenv("RAG_CHUNK_OVERLAP", "800"))
        self.top_k = int(os.getenv("RAG_TOP_K", "6"))
        self.similarity_threshold = float(os.getenv("RAG_SIMILARITY_THRESHOLD", "0.2"))
        model_name = os.getenv("RAG_MODEL", "paraphrase-multilingual-MiniLM-L12-v2")

        print(f"🔄 Cargando modelo de embeddings ({model_name})...", flush=True)
        self.model = SentenceTransformer(model_name)
        print("✅ Modelo de embeddings cargado.", flush=True)
        self._load_documents()

    def _get_file_hash(self, filepath):
        hasher = hashlib.md5()
        with open(filepath, 'rb') as f:
            buf = f.read()
            hasher.update(buf)
        return hasher.hexdigest()

    def _load_documents(self):
        if not os.path.exists(self.docs_dir):
            print(f"❌ ERROR: Carpeta no encontrada: {self.docs_dir}", flush=True)
            return

        cache_data = {}
        if os.path.exists(self.cache_file):
            try:
                with open(self.cache_file, 'rb') as f:
                    cache_data = pickle.load(f)
                print(f"💾 Caché encontrada: {len(cache_data)} archivos.", flush=True)
            except Exception as e:
                print(f"⚠️ Error cargando caché: {e}", flush=True)

        updated_cache = cache_data.copy()

        pdf_files = sorted([f for f in os.listdir(self.docs_dir) if f.lower().endswith('.pdf')])
        print(f"📂 Encontrados {len(pdf_files)} PDFs.", flush=True)

        for filename in pdf_files:
            path = os.path.join(self.docs_dir, filename)
            current_hash = self._get_file_hash(path)

            if filename in cache_data and cache_data[filename].get('hash') == current_hash:
                print(f"⏩ {filename} ya está en caché.", flush=True)
                self.documents.extend(cache_data[filename]['docs'])
            else:
                print(f"📄 Indexando: {filename}...", flush=True)
                try:
                    reader = pypdf.PdfReader(path)
                    file_docs = []
                    text = ""
                    for page in reader.pages:
                        extracted = page.extract_text()
                        if extracted:
                            text += extracted + "\n"

                    if not text.strip():
                        print(f"⚠️ {filename} parece estar vacío o ser un escaneo sin texto.", flush=True)
                        continue

                    all_chunks = []
                    for i in range(0, len(text), self.chunk_size - self.overlap):
                        chunk = text[i:i + self.chunk_size].strip()
                        if len(chunk) > 50:
                            all_chunks.append(chunk)

                    print(f"   - {len(all_chunks)} fragmentos generando embeddings...", flush=True)
                    embeddings = self.model.encode(all_chunks, show_progress_bar=True)

                    for idx, embedding in enumerate(embeddings):
                        file_docs.append({
                            'source': filename,
                            'content': all_chunks[idx],
                            'embedding': embedding.tolist()
                        })

                    self.documents.extend(file_docs)
                    updated_cache[filename] = {'hash': current_hash, 'docs': file_docs}
                    with open(self.cache_file, 'wb') as f:
                        pickle.dump(updated_cache, f)
                    print(f"✅ Finalizado: {filename}", flush=True)

                except Exception as e:
                    print(f"❌ Error procesando {filename}: {e}", flush=True)

        print(f"🚀 RAG listo con {len(self.documents)} fragmentos.", flush=True)

    def search(self, query, top_k=None):
        if not self.documents:
            print("⚠️ Búsqueda fallida: RAG vacío.", flush=True)
            return ""

        try:
            query_embedding = self.model.encode(query)

            def cosine_similarity(a, b):
                dot_product = np.dot(a, b)
                norm_a = np.linalg.norm(a)
                norm_b = np.linalg.norm(b)
                if norm_a == 0 or norm_b == 0: return 0
                return dot_product / (norm_a * norm_b)

            similarities = []
            for doc in self.documents:
                score = cosine_similarity(query_embedding, doc['embedding'])
                similarities.append((score, doc))

            similarities.sort(key=lambda x: x[0], reverse=True)

            k = top_k if top_k is not None else self.top_k
            context = "Contexto extraído de los documentos (usa esto como base principal):\n\n"
            found = False
            for score, doc in similarities[:k]:
                if score > self.similarity_threshold:
                    found = True
                    context += f"[Archivo: {doc['source']}] (Similitud: {score:.2f})\n{doc['content']}\n\n"

            return context if found else ""
        except Exception as e:
            print(f"❌ Error en búsqueda: {e}", flush=True)
            return ""

    def get_filenames(self):
        return sorted(list(set(doc['source'] for doc in self.documents)))

rag_instance = None

def get_rag(docs_dir):
    global rag_instance
    if rag_instance is None:
        rag_instance = LocalRAG(docs_dir)
    return rag_instance
