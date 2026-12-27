# Small Ollama models on AWS for a CPU demo

`qwen-cpu.yaml` creates one EC2 `t4g.small` (Arm CPU, 2 GiB RAM), an encrypted 16 GiB root disk and a security group allowing SSH from one IPv4 address. It installs Ollama and pulls the selected `ModelTag` at boot. The default is `gemma3:270m-it-q8_0`. Select `functiongemma:270m-it-q8_0` for a model tuned for tool calling or `qwen3:0.6b` for the previous model. Ollama listens only on the instance's loopback interface. Access it through an SSH tunnel.

## Cost and limitations

This is a **CPU experiment**, with no GPU. AWS currently lists `t4g.small` as Free Tier eligible for the credit-based plan. New Free plan accounts receive credits and the plan lasts at most six months or until credits run out. Eligibility and remaining credits depend on your account. Check the AWS console and pricing before launch. EC2, EBS, public IPv4 and data transfer can consume credits or incur charges on a paid plan. The template uses standard CPU credits to avoid surplus CPU charges. It does not automatically shut down or guarantee a zero bill. Set billing alerts and delete the stack when finished. Billing alerts are not spending caps.

The small instance can be slow and may run out of memory under load. Run one request at a time. Nova currently requires a GPU-resident model, so its existing inference path will reject this CPU server even through a tunnel. Connecting Nova requires an explicit CPU-capable provider or opt-in CPU mode and corresponding readiness/dashboard changes.

## Launch in the AWS console

1. Sign in to AWS. Check your Free Tier plan and credits under Billing. Choose a region where `t4g.small` is available.
2. Create or select an EC2 SSH key pair and keep its private key safely on your computer. Find your public IPv4 address.
3. Open CloudFormation, select **Create stack** with new resources, and upload `qwen-cpu.yaml` as the template.
4. Enter a stack name. Select a VPC and a public subnet in that same VPC with an internet gateway route. Select the key pair and `ModelTag`. Enter your public IPv4 address with `/32` for `SshCidr`. Leave `ArmAmi` at its default.
5. Review the resources and create the stack. Check the **Outputs** tab for the public IP and tunnel command. Stack completion may precede model download completion.
6. If startup fails, SSH into the instance and inspect `sudo tail -n 100 /var/log/cloud-init-output.log` and `sudo systemctl status ollama`.

## Test the API from Windows PowerShell

Replace the key path and IP with your values. Keep this terminal open while using the model.

```powershell
ssh -i C:\path\to\key.pem -N -L 127.0.0.1:11435:127.0.0.1:11434 ec2-user@PUBLIC_IP
```

In another terminal, run:

```powershell
Invoke-RestMethod http://127.0.0.1:11435/api/tags
$body = @{
  model = 'gemma3:270m-it-q8_0'
  messages = @(@{ role = 'user'; content = 'Hello' })
  stream = $false
} | ConvertTo-Json -Depth 6
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:11435/api/chat -ContentType 'application/json' -Body $body
```

Use the tag selected in `ModelTag` if you changed it. For tool calling, send `tools` schemas in the chat request. Plain Gemma 3 may lack native tool support in Ollama; FunctionGemma is designed for function calling. Keep tool execution and credentials in the FastAPI backend. Never open port 11434 to the internet. A remote backend can use a privately managed tunnel or authenticated TLS gateway, with the corresponding network access configured separately.

## Clean up

Delete the CloudFormation stack when finished. Verify the instance and its root volume were deleted in EC2. Stopping the instance alone can leave billable storage.

Official references: [EC2 Free Tier](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-free-tier-usage.html), [AWS Free Tier plans](https://aws.amazon.com/free/), [Ollama Linux installation](https://docs.ollama.com/linux).
