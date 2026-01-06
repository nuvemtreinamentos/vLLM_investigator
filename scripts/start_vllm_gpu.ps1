param(
    [string]$Image = "vllm/vllm-openai:latest",
    [int]$Port = 8001
)

# Starts vLLM OpenAI-compatible server with a larger context window for vision prompts.
# Uses .env to supply HUGGING_FACE_HUB_TOKEN and other settings.
# Example:
#   ./scripts/start_vllm_gpu.ps1 -Image yourrepo/vllm-cu126:latest -Port 8001

Write-Host "Starting vLLM server on port $Port using image '$Image'..."
try { docker rm -f vllm-gpu | Out-Null } catch {}

docker run -d --name vllm-gpu --gpus all -p "${Port}:8000" --env-file .env $Image `
  --model Qwen/Qwen3-VL-4B-Instruct `
  --dtype float16 `
  --tensor-parallel-size 1 `
  --gpu-memory-utilization 0.90 `
  --max-model-len 4096 `
  --max-num-seqs 1 `
  --enforce-eager `
  --trust-remote-code

docker ps --format "table {{.ID}}\t{{.Names}}\t{{.Image}}\t{{.Ports}}\t{{.Status}}" | Select-String vllm-gpu | Out-Host
