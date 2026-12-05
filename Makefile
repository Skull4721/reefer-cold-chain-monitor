.PHONY: install test lint demo simulate dashboard tf-init tf-plan tf-apply tf-destroy

install:
	pip install -r requirements-dev.txt
	cd dashboard && npm install

test:
	pytest --cov --cov-report=term-missing
	cd dashboard && npm test

lint:
	ruff check .
	terraform fmt -check -recursive infra

## Run the full pipeline locally, no AWS needed
demo:
	python scripts/local_demo.py --trailers 20 --minutes 180

## Dashboard on demo data at http://localhost:5173
dashboard:
	cd dashboard && npm run dev

## Stream simulated readings into the deployed queue (needs AWS creds)
simulate:
	python simulator/simulate.py --trailers 20 --minutes 600 --realtime --interval 5 \
		--sink sqs --queue-url $$(terraform -chdir=infra/terraform output -raw readings_queue_url) \
		--force-failure TRL-1002

tf-init:
	terraform -chdir=infra/terraform init -backend-config=backend.hcl

tf-plan:
	terraform -chdir=infra/terraform plan

tf-apply:
	terraform -chdir=infra/terraform apply

tf-destroy:
	terraform -chdir=infra/terraform destroy
