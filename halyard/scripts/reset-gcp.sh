#!/bin/bash

gcloud config set project "${PROJECT}"
gsutil cp gs://${BUCKET}/.kube/config /${USER}/.kube/config
